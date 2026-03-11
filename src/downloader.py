#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Modulo 00 - Downloader de Audios do YouTube
Realiza download de audios e legendas em portugues do YouTube
"""

import sys
import csv
import time
import random
import logging
import shutil
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Tuple

# Adiciona o diretorio raiz ao path para importar config
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import DOWNLOADER, PROJECT_ROOT, TRANSFER

try:
    import yt_dlp
except ImportError:
    print("ERRO: yt-dlp nao esta instalado!")
    print("Instale com: pip install yt-dlp")
    sys.exit(1)


# ============================================================================
# CONFIGURACAO DE LOGGING
# ============================================================================

def configurar_logging() -> None:
    pasta_logs = PROJECT_ROOT / 'arquivos' / 'links_download'
    pasta_logs.mkdir(parents=True, exist_ok=True)

    arquivo_log = pasta_logs / 'output.log'

    for handler in logging.root.handlers[:]:
        logging.root.removeHandler(handler)

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s | %(levelname)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        handlers=[
            logging.FileHandler(arquivo_log, mode='w', encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )

    logging.info("=" * 70)
    logging.info("INICIANDO MODULO DOWNLOADER")
    logging.info("=" * 70)


# ============================================================================
# OPCOES CENTRALIZADAS DO YT-DLP
# ============================================================================

def _aplicar_cookies(opts: Dict, apenas_info: bool, indice_navegador: int = 0) -> Dict:
    """
    Aplica configuracao de cookies nas opts do yt-dlp conforme config.
    indice_navegador controla qual navegador da lista tentar (fallback).
    """
    modo = DOWNLOADER['cookies']['modo']

    if modo == 'nenhum':
        return opts

    if modo == 'arquivo':
        caminhos_cookies = [
            PROJECT_ROOT / 'cookies.txt',
            PROJECT_ROOT / 'arquivos' / 'cookies.txt',
        ]
        arquivo_cookies = next((p for p in caminhos_cookies if p.exists()), None)
        if arquivo_cookies:
            opts['cookiefile'] = str(arquivo_cookies)
            if apenas_info:
                logging.info(f"Cookies: arquivo {arquivo_cookies.name}")
        else:
            logging.warning("Modo 'arquivo' configurado mas cookies.txt nao encontrado.")
        return opts

    # modo == 'browser'
    navegadores = DOWNLOADER['cookies']['navegadores']
    if not navegadores or indice_navegador >= len(navegadores):
        logging.warning("Nenhum navegador disponivel para cookies. Prosseguindo sem cookies.")
        return opts

    navegador = navegadores[indice_navegador]
    opts['cookiesfrombrowser'] = (navegador, None, None, None)
    if apenas_info:
        logging.info(f"Cookies: navegador '{navegador}'")

    return opts


def get_ydl_opts(pasta_output: Optional[Path] = None, apenas_info: bool = False, indice_navegador: int = 0) -> Dict:
    """
    Gera opcoes do yt-dlp com anti-bloqueio baseado no config.
    indice_navegador permite fallback entre navegadores configurados.
    """
    retries = DOWNLOADER['anti_bloqueio']['retries']

    opts = {
        'quiet': True,
        'no_warnings': True,
        'nocheckcertificate': True,
        'ignoreerrors': False,
        'socket_timeout': 30,
        'retries': retries,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
            'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        },
        'sleep_interval': DOWNLOADER['delays']['entre_videos_playlist']['minimo_segundos'],
        'max_sleep_interval': DOWNLOADER['delays']['entre_videos_playlist']['maximo_segundos'],
    }

    opts = _aplicar_cookies(opts, apenas_info, indice_navegador)

    if pasta_output:
        opts['outtmpl'] = str(pasta_output / '%(id)s.%(ext)s')

    return opts


# ============================================================================
# VALIDACAO DE COOKIES
# ============================================================================

def validar_cookies() -> bool:
    if not DOWNLOADER['anti_bloqueio']['validar_cookies_inicio']:
        return True

    modo = DOWNLOADER['cookies']['modo']
    logging.info(f"Validando cookies (modo: {modo})...")

    url_teste = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    opts = get_ydl_opts(apenas_info=True)
    opts['ignoreerrors'] = True
    # skip_download e extract_flat evitam erro de formato durante validacao
    opts['skip_download'] = True
    opts['extract_flat'] = True

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url_teste, download=False)
            # basta retornar titulo: confirma que o YouTube respondeu normalmente
            if info and info.get('title'):
                logging.info(f"Cookies validos. Titulo obtido: '{info['title']}'")
                return True
            else:
                logging.warning("Cookies possivelmente invalidos.")
                return False
    except Exception as e:
        logging.warning(f"Erro na validacao de cookies: {e}")
        return False


# ============================================================================
# DETECCAO E TRATAMENTO DE RATE LIMIT
# ============================================================================

def is_rate_limit_error(erro: str) -> bool:
    indicadores = ['rate-limited', 'rate limited', 'too many requests', '429', 'try again later']
    return any(ind in erro.lower() for ind in indicadores)


def is_bot_detection_error(erro: str) -> bool:
    indicadores = ["confirm you're not a bot", "sign in to confirm"]
    return any(ind in erro.lower() for ind in indicadores)


def pausar_por_rate_limit() -> None:
    minutos = DOWNLOADER['anti_bloqueio']['pausa_rate_limit_minutos']
    segundos = minutos * 60

    logging.warning(f"RATE LIMIT detectado. Pausando por {minutos} minutos...")
    logging.warning(f"Retomando em: {datetime.now().strftime('%H:%M:%S')} + {minutos}min")

    while segundos > 0:
        time.sleep(min(300, segundos))
        segundos -= 300
        if segundos > 0:
            logging.info(f"Aguardando rate limit... {segundos // 60} minutos restantes.")

    logging.info("Pausa por rate limit encerrada. Retomando downloads.")


# ============================================================================
# CHECKPOINT
# ============================================================================

CHECKPOINT_PATH = PROJECT_ROOT / 'arquivos' / 'links_download' / '.checkpoint'


def salvar_checkpoint(url: str) -> None:
    try:
        CHECKPOINT_PATH.write_text(url, encoding='utf-8')
    except Exception as e:
        logging.error(f"Erro ao salvar checkpoint: {e}")


def limpar_checkpoint() -> None:
    try:
        if CHECKPOINT_PATH.exists():
            CHECKPOINT_PATH.unlink()
    except Exception as e:
        logging.error(f"Erro ao limpar checkpoint: {e}")


# ============================================================================
# VALIDACOES INICIAIS
# ============================================================================

def validar_ambiente() -> bool:
    pasta_links = PROJECT_ROOT / 'arquivos' / 'links_download'
    pasta_tmp = PROJECT_ROOT / TRANSFER['pasta_local_tmp']

    pasta_links.mkdir(parents=True, exist_ok=True)
    pasta_tmp.mkdir(parents=True, exist_ok=True)

    csv_path = pasta_links / 'links.csv'
    if not csv_path.exists():
        logging.error(f"CSV nao encontrado: {csv_path}")
        return False

    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            if 'url_link' not in (reader.fieldnames or []):
                logging.error("CSV deve ter coluna 'url_link' no header")
                return False
    except Exception as e:
        logging.error(f"Erro ao ler CSV: {e}")
        return False

    log_sucesso = pasta_links / 'download_sucesso.txt'
    log_rejeitado = pasta_links / 'download_rejeitado.txt'

    if not log_sucesso.exists():
        log_sucesso.write_text('url_link_sucesso\n', encoding='utf-8')
    if not log_rejeitado.exists():
        log_rejeitado.write_text('url_link_rejeitado\n', encoding='utf-8')

    logging.info("Ambiente validado com sucesso.")
    return True


# ============================================================================
# EXTRACAO DE VIDEO ID DA URL
# ============================================================================

def extrair_video_id_da_url(url: str) -> Optional[str]:
    patterns = [
        r'(?:youtube\.com\/watch\?v=|youtu\.be\/)([a-zA-Z0-9_-]{11})',
        r'youtube\.com\/embed\/([a-zA-Z0-9_-]{11})',
        r'youtube\.com\/v\/([a-zA-Z0-9_-]{11})',
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def is_playlist_ou_canal(url: str) -> bool:
    indicadores = ['playlist', '/channel/', '/c/', '/@', '/user/']
    return any(ind in url.lower() for ind in indicadores)


def normalizar_url_canal(url: str) -> str:
    """
    Para URLs de canal (/@, /channel/, /c/, /user/), garante que aponta
    para a aba /videos. Sem isso o yt-dlp retorna apenas videos em destaque.
    URLs de playlist ou video individual nao sao alteradas.
    """
    url_lower = url.lower().rstrip('/')
    indicadores_canal = ['/channel/', '/c/', '/@', '/user/']
    is_canal = any(ind in url_lower for ind in indicadores_canal)

    if not is_canal:
        return url

    # ja aponta para uma aba especifica: nao altera
    abas = ['/videos', '/shorts', '/streams', '/playlists', '/podcasts']
    if any(aba in url_lower for aba in abas):
        return url

    url_normalizada = url.rstrip('/') + '/videos'
    logging.info(f"URL do canal normalizada para aba /videos: {url_normalizada}")
    return url_normalizada


# ============================================================================
# MANIPULACAO DE CSV
# ============================================================================

def ler_links_csv() -> List[str]:
    csv_path = PROJECT_ROOT / 'arquivos' / 'links_download' / 'links.csv'
    links = []
    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                url = row.get('url_link', '').strip()
                if url:
                    links.append(url)
    except Exception as e:
        logging.error(f"Erro ao ler CSV: {e}")
    return links


def remover_linha_csv(url_removida: str) -> None:
    csv_path = PROJECT_ROOT / 'arquivos' / 'links_download' / 'links.csv'
    try:
        linhas = []
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames
            for row in reader:
                if row['url_link'].strip() != url_removida:
                    linhas.append(row)

        with open(csv_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(linhas)
    except Exception as e:
        logging.error(f"Erro ao remover linha do CSV: {e}")


# ============================================================================
# LOGS DE SUCESSO E REJEICAO
# ============================================================================

def registrar_sucesso(url: str) -> None:
    log_path = PROJECT_ROOT / 'arquivos' / 'links_download' / 'download_sucesso.txt'
    try:
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"{url}\n")
    except Exception as e:
        logging.error(f"Erro ao registrar sucesso: {e}")


def registrar_rejeitado(url: str, motivo: str = "") -> None:
    log_path = PROJECT_ROOT / 'arquivos' / 'links_download' / 'download_rejeitado.txt'
    try:
        with open(log_path, 'a', encoding='utf-8') as f:
            linha = f"{url}" + (f" | {motivo}" if motivo else "")
            f.write(f"{linha}\n")
        logging.warning(f"Rejeitado: {url} | {motivo}")
    except Exception as e:
        logging.error(f"Erro ao registrar rejeitado: {e}")


# ============================================================================
# EXTRACAO DE INFORMACOES DO VIDEO
# ============================================================================

def extrair_info_video(url: str, indice_navegador: int = 0) -> Optional[Dict]:
    """
    Extrai informacoes do video sem baixar.
    Para canais e playlists, usa extract_flat para evitar resolucao de
    formatos de cada video (evita erro 'Requested format is not available').
    indice_navegador permite fallback entre navegadores em caso de bot detection.
    """
    opts = get_ydl_opts(apenas_info=True, indice_navegador=indice_navegador)
    opts['ignoreerrors'] = False

    # extract_flat: lista entries sem processar cada video individualmente
    # necessario para canais e playlists; para videos individuais e ignorado
    opts['extract_flat'] = 'in_playlist'

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=False)

    except yt_dlp.utils.DownloadError as e:
        erro_str = str(e)

        # Fallback para proximo navegador em bot detection
        if is_bot_detection_error(erro_str):
            navegadores = DOWNLOADER['cookies']['navegadores']
            proximo = indice_navegador + 1
            if proximo < len(navegadores):
                logging.warning(f"Bot detection com '{navegadores[indice_navegador]}'. Tentando '{navegadores[proximo]}'...")
                return extrair_info_video(url, indice_navegador=proximo)
            # Esgotou navegadores, tenta sem cookies
            if indice_navegador < len(navegadores):
                logging.warning("Todos os navegadores falharam. Tentando sem cookies...")
                opts_sem = get_ydl_opts(apenas_info=True, indice_navegador=999)
                opts_sem.pop('cookiesfrombrowser', None)
                opts_sem.pop('cookiefile', None)
                try:
                    with yt_dlp.YoutubeDL(opts_sem) as ydl:
                        return ydl.extract_info(url, download=False)
                except Exception as e2:
                    logging.error(f"Falha sem cookies em extrair_info: {e2}")
                    return None

        # Rate limit - pausa e retenta
        if is_rate_limit_error(erro_str):
            pausar_por_rate_limit()
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    return ydl.extract_info(url, download=False)
            except Exception as e2:
                logging.error(f"Falha apos pausa de rate limit: {e2}")
                return None

        logging.error(f"Erro ao extrair info de {url}: {erro_str}")
        return None

    except Exception as e:
        logging.error(f"Erro inesperado ao extrair info de {url}: {e}")
        return None


def identificar_tipo_url(info: Dict) -> str:
    if info.get('_type') == 'playlist' or 'entries' in info:
        return 'playlist'
    return 'video'


# ============================================================================
# FILTROS
# ============================================================================

def filtrar_por_duracao(duracao_segundos: int) -> bool:
    min_dur = DOWNLOADER['filtros']['duracao']['minima_segundos']
    max_dur = DOWNLOADER['filtros']['duracao']['maxima_segundos']

    if duracao_segundos < min_dur:
        logging.warning(f"Video muito curto: {duracao_segundos}s (minimo: {min_dur}s)")
        return False
    if duracao_segundos > max_dur:
        logging.warning(f"Video muito longo: {duracao_segundos}s (maximo: {max_dur}s)")
        return False
    return True


def validar_formato_data(data_str: str) -> bool:
    if data_str == '0':
        return True
    try:
        dia, mes, ano = data_str.split('-')
        datetime(int(ano), int(mes), int(dia))
        return True
    except Exception:
        return False


def converter_data_para_comparacao(data_str: str) -> Optional[int]:
    if data_str == '0':
        return None
    try:
        dia, mes, ano = data_str.split('-')
        return int(f"{ano}{mes.zfill(2)}{dia.zfill(2)}")
    except Exception:
        return None


def filtrar_por_data_upload(upload_date: Optional[str]) -> Tuple[bool, str]:
    data_min_str = DOWNLOADER['filtros']['data_upload']['minima']
    data_max_str = DOWNLOADER['filtros']['data_upload']['maxima']

    if not validar_formato_data(data_min_str):
        logging.error(f"Data minima invalida no config: '{data_min_str}'")
        sys.exit(1)
    if not validar_formato_data(data_max_str):
        logging.error(f"Data maxima invalida no config: '{data_max_str}'")
        sys.exit(1)

    data_min = converter_data_para_comparacao(data_min_str)
    data_max = converter_data_para_comparacao(data_max_str)

    if not upload_date:
        return True, ""

    try:
        video_date = int(upload_date)
    except Exception:
        return True, ""

    if data_min and video_date < data_min:
        return False, f"Upload muito antigo: {upload_date} < {data_min_str}"
    if data_max and video_date > data_max:
        return False, f"Upload muito recente: {upload_date} > {data_max_str}"

    return True, ""


# ============================================================================
# DOWNLOAD DE LEGENDAS
# ============================================================================

def baixar_legenda(video_id: str, url: str, idioma: str, is_auto: bool, pasta_output: Path, indice_navegador: int = 0) -> Optional[str]:
    tipo = 'auto' if is_auto else 'manual'
    arquivo_legenda = pasta_output / f"{tipo}_{video_id}.txt"

    opts = get_ydl_opts(pasta_output, indice_navegador=indice_navegador)
    opts.update({
        'skip_download': True,
        'writesubtitles': True,
        'writeautomaticsub': is_auto,
        'subtitleslangs': [idioma],
        'subtitlesformat': 'vtt/srv3/srt',
        'outtmpl': str(pasta_output / video_id),
    })

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

        for extensao in ['vtt', 'srv3', 'srt']:
            arquivo_temp = pasta_output / f"{video_id}.{idioma}.{extensao}"
            if arquivo_temp.exists():
                arquivo_temp.rename(arquivo_legenda)
                logging.info(f"Legenda salva ({extensao}): {arquivo_legenda.name}")
                return extensao

        logging.warning(f"Arquivo de legenda nao encontrado para {idioma}")
        return None

    except Exception as e:
        # Fallback para proximo navegador em bot detection
        erro_str = str(e)
        if is_bot_detection_error(erro_str):
            navegadores = DOWNLOADER['cookies']['navegadores']
            proximo = indice_navegador + 1
            if proximo < len(navegadores):
                logging.warning(f"Bot detection em legenda. Tentando '{navegadores[proximo]}'...")
                return baixar_legenda(video_id, url, idioma, is_auto, pasta_output, indice_navegador=proximo)
        logging.error(f"Erro ao baixar legenda {idioma}: {e}")
        return None


def verificar_e_baixar_legendas(video_id: str, info: Dict, pasta_output: Path) -> Tuple[bool, Dict]:
    prioridades = DOWNLOADER['legendas']['prioridade']

    if not prioridades:
        logging.warning("Lista de prioridades de legendas vazia!")
        return False, {}

    subtitles = info.get('subtitles', {})
    auto_captions = info.get('automatic_captions', {})

    logging.info(f"Verificando legendas para {video_id}...")

    for prioridade in prioridades:
        try:
            partes = prioridade.rsplit('-', 1)
            if len(partes) != 2:
                logging.error(f"Formato invalido na prioridade: '{prioridade}'")
                continue

            idioma, tipo = partes
            is_auto = (tipo == 'auto')
            fonte = auto_captions if is_auto else subtitles

            if idioma in fonte:
                logging.info(f"Tentando legenda: {idioma} ({'automatica' if is_auto else 'manual'})")
                formato = baixar_legenda(video_id, info['webpage_url'], idioma, is_auto, pasta_output)
                if formato:
                    return True, {'tipo': tipo, 'idioma': idioma, 'formato_original': formato}
                logging.warning(f"Falha ao baixar legenda {idioma} ({tipo})")

        except Exception as e:
            logging.error(f"Erro ao processar prioridade '{prioridade}': {e}")
            continue

    logging.warning("Nenhuma legenda encontrada nas prioridades configuradas")
    return False, {}


# ============================================================================
# DOWNLOAD DE AUDIO
# ============================================================================

def baixar_audio(video_id: str, url: str, pasta_output: Path, indice_navegador: int = 0) -> bool:
    formato = DOWNLOADER['audio']['formato']
    bitrate = DOWNLOADER['audio']['bitrate_kbps']
    sample_rate = DOWNLOADER['audio']['sample_rate_hz']

    arquivo_audio = pasta_output / f"{video_id}.{formato}"

    opts = get_ydl_opts(pasta_output, indice_navegador=indice_navegador)
    opts.update({
        'format': 'bestaudio/best',
        'outtmpl': str(pasta_output / video_id),
        'quiet': False,
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': formato,
        }],
    })

    if bitrate > 0:
        opts['postprocessors'][0]['preferredquality'] = str(bitrate)

    if sample_rate > 0:
        opts['postprocessor_args'] = ['-ar', str(sample_rate)]

    try:
        logging.info(f"Iniciando download de audio: {video_id}")
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

        if arquivo_audio.exists():
            logging.info(f"Audio baixado com sucesso: {arquivo_audio.name}")
            return True

        # Fallback: qualquer arquivo de audio foi criado
        arquivos = list(pasta_output.glob(f"{video_id}.*"))
        arquivos_audio = [a for a in arquivos if not a.name.endswith('.txt') and not a.name.endswith('.json')]
        if arquivos_audio:
            logging.warning(f"Audio em formato alternativo: {arquivos_audio[0].name}")
            return True

        logging.error(f"Arquivo de audio nao criado: {arquivo_audio}")
        return False

    except yt_dlp.utils.DownloadError as e:
        erro_str = str(e)

        # Fallback para proximo navegador em bot detection
        if is_bot_detection_error(erro_str):
            navegadores = DOWNLOADER['cookies']['navegadores']
            proximo = indice_navegador + 1
            if proximo < len(navegadores):
                logging.warning(f"Bot detection em audio. Tentando '{navegadores[proximo]}'...")
                return baixar_audio(video_id, url, pasta_output, indice_navegador=proximo)

        # Rate limit - pausa e retenta
        if is_rate_limit_error(erro_str):
            pausar_por_rate_limit()
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([url])
                return arquivo_audio.exists()
            except Exception as e2:
                logging.error(f"Falha apos pausa de rate limit no audio: {e2}")
                return False

        logging.error(f"Erro ao baixar audio {video_id}: {erro_str}")
        return False

    except Exception as e:
        logging.error(f"Erro inesperado ao baixar audio {video_id}: {e}")
        return False


# ============================================================================
# METADATA
# ============================================================================

def criar_metadata(video_info: Dict, url_original: str, info_legenda: Dict, pasta_output: Path) -> None:
    video_id = video_info.get('id')
    upload_date_raw = video_info.get('upload_date')

    upload_date_formatado = 'N/A'
    if upload_date_raw:
        try:
            ano = upload_date_raw[:4]
            mes = upload_date_raw[4:6]
            dia = upload_date_raw[6:8]
            upload_date_formatado = f"{dia}-{mes}-{ano}"
        except Exception:
            upload_date_formatado = upload_date_raw

    metadata = {
        'video_id': video_id,
        'titulo': video_info.get('title', 'N/A'),
        'url_original': url_original,
        'duracao_segundos': video_info.get('duration', 0),
        'upload_date': upload_date_formatado,
        'download_date': datetime.now().strftime('%d-%m-%Y'),
        'legenda': info_legenda,
    }

    arquivo_metadata = pasta_output / f"metadata_{video_id}.json"
    try:
        with open(arquivo_metadata, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        logging.info(f"Metadados salvos: {arquivo_metadata.name}")
    except Exception as e:
        logging.error(f"Erro ao salvar metadados: {e}")


# ============================================================================
# TRANSFERENCIA PARA SERVIDOR (RSYNC)
# ============================================================================

def transferir_para_servidor(pasta_video: Path) -> bool:
    """
    Transfere pasta do video para o servidor via rsync sobre SSH.
    Remove os arquivos locais apos transferencia bem-sucedida (--remove-source-files).
    Retorna True se a transferencia foi bem-sucedida.
    """
    if not TRANSFER['ativo']:
        logging.info("Transfer desativado no config. Arquivo mantido localmente.")
        return True

    ssh_host = TRANSFER['ssh_host']
    destino = TRANSFER['destino_remoto']

    # Sem barra final em pasta_video: rsync cria a subpasta {video_id} no destino
    destino_completo = f"{ssh_host}:{destino}"

    limpar = TRANSFER['limpar_apos_transferencia']

    cmd = ['rsync', '-avz']
    if limpar:
        cmd.append('--remove-source-files')
    cmd += ['-e', 'ssh', str(pasta_video), destino_completo]

    logging.info(f"Transferindo para servidor: {pasta_video.name} -> {destino_completo}")

    try:
        resultado = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,           # 5 minutos de timeout por video
        )

        if resultado.returncode == 0:
            logging.info(f"Transferencia concluida: {pasta_video.name}")
            if limpar:
                # Remove pasta local vazia apos rsync limpar os arquivos
                try:
                    pasta_video.rmdir()
                except OSError:
                    pass  # pasta nao estava vazia, nao e critico
            else:
                logging.info(f"Arquivos mantidos em tmp/ (limpar_apos_transferencia=False)")
            return True
        else:
            logging.error(f"Falha no rsync (codigo {resultado.returncode}): {resultado.stderr.strip()}")
            return False

    except subprocess.TimeoutExpired:
        logging.error(f"Timeout na transferencia de {pasta_video.name}")
        return False
    except FileNotFoundError:
        logging.error("rsync nao encontrado. Instale com: sudo apt install rsync")
        return False
    except Exception as e:
        logging.error(f"Erro inesperado na transferencia: {e}")
        return False


# ============================================================================
# PROCESSAMENTO DE VIDEOS
# ============================================================================

def verificar_existencia_no_servidor(video_id: str) -> bool:
    """
    Verifica se o arquivo {video_id}.json ja existe na pasta de verificacao
    configurada no servidor remoto via SSH.
    Retorna True se ja existir, False caso contrario.
    """
    if not TRANSFER['ativo']:
        return False

    ssh_host = TRANSFER['ssh_host']
    pasta_json = TRANSFER['pasta_verificacao_json']
    arquivo_remoto = f"{pasta_json}/{video_id}.json"

    try:
        resultado = subprocess.run(
            ['ssh', ssh_host, f'test -f "{arquivo_remoto}" && echo exists || echo not_found'],
            capture_output=True,
            text=True,
            timeout=15,
        )
        existe = resultado.stdout.strip() == 'exists'
        if existe:
            logging.info(f"JSON de {video_id} encontrado no servidor. Pulando.")
        return existe
    except subprocess.TimeoutExpired:
        logging.warning(f"Timeout ao verificar {video_id}.json no servidor. Prosseguindo com download.")
        return False
    except Exception as e:
        logging.warning(f"Erro ao verificar servidor para {video_id}: {e}. Prosseguindo com download.")
        return False


def processar_video(video_info: Dict, url_original: str) -> bool:
    """
    Processa um video individual.
    Retorna True se houve download efetivo, False se pulou ou falhou.
    """
    video_id = video_info.get('id')
    titulo = video_info.get('title', 'Sem titulo')
    duracao = video_info.get('duration', 0)
    upload_date = video_info.get('upload_date')

    logging.info("-" * 70)
    logging.info(f"Processando: {titulo}")
    logging.info(f"ID: {video_id} | Duracao: {duracao}s | Upload: {upload_date or 'N/A'}")

    # Pasta de saida na area temporaria local
    # Verifica existencia no servidor antes de baixar
    if not DOWNLOADER['comportamento']['sobrescrever']:
        if verificar_existencia_no_servidor(video_id):
            return False

    pasta_tmp = PROJECT_ROOT / TRANSFER['pasta_local_tmp']
    pasta_output = pasta_tmp / video_id

    pasta_output.mkdir(parents=True, exist_ok=True)

    try:
        # Filtros
        if not filtrar_por_duracao(duracao):
            registrar_rejeitado(url_original, f"Duracao fora dos limites: {duracao}s")
            shutil.rmtree(pasta_output, ignore_errors=True)
            return False

        passou, motivo = filtrar_por_data_upload(upload_date)
        if not passou:
            logging.warning(f"Video rejeitado: {motivo}")
            registrar_rejeitado(url_original, motivo)
            shutil.rmtree(pasta_output, ignore_errors=True)
            return False

        # Download de legendas
        info_legenda = {}
        if DOWNLOADER['legendas']['ativar']:
            tem_legenda, info_legenda = verificar_e_baixar_legendas(video_id, video_info, pasta_output)
            if not tem_legenda:
                if DOWNLOADER['legendas']['obrigatoria']:
                    logging.warning("Legenda obrigatoria nao encontrada. Rejeitando video.")
                    registrar_rejeitado(url_original, "Sem legendas disponiveis")
                    shutil.rmtree(pasta_output, ignore_errors=True)
                    return False
                else:
                    logging.warning("Legenda nao encontrada. Continuando sem legenda.")
        else:
            logging.info("Download de legendas desativado no config.")

        # Download de audio
        if not baixar_audio(video_id, video_info['webpage_url'], pasta_output):
            registrar_rejeitado(url_original, "Erro ao baixar audio")
            shutil.rmtree(pasta_output, ignore_errors=True)
            return False

        # Metadados
        criar_metadata(video_info, url_original, info_legenda, pasta_output)

        # Transferencia para servidor
        transferencia_ok = transferir_para_servidor(pasta_output)
        if not transferencia_ok:
            logging.warning(f"Transferencia falhou para {video_id}. Arquivo mantido em tmp.")

        registrar_sucesso(url_original)
        logging.info(f"Download concluido com sucesso: {video_id}")
        return True

    except Exception as e:
        logging.error(f"Erro ao processar video {video_id}: {e}")
        registrar_rejeitado(url_original, f"Erro: {str(e)}")
        shutil.rmtree(pasta_output, ignore_errors=True)
        return False


def processar_playlist_ou_canal(info: Dict, url_original: str) -> int:
    """
    Processa playlist ou canal.
    Retorna o numero de downloads efetivos realizados.
    """
    entries = info.get('entries', [])
    titulo = info.get('title', 'Sem titulo')
    limit = DOWNLOADER['quantidade']['limit']

    if limit > 0:
        entries = entries[:limit]
        logging.info(f"Aplicando limite de {limit} videos")

    total = len(entries)
    logging.info(f"Processando playlist: {titulo} ({total} videos)")

    downloads_efetivos = 0

    for idx, entry in enumerate(entries, 1):
        logging.info(f"[{idx}/{total}] Processando video da playlist...")

        video_id = entry.get('id')
        if not video_id:
            logging.error(f"Video {idx} sem ID. Pulando...")
            continue

        # Verifica existencia no servidor antes de chamar yt-dlp
        if not DOWNLOADER['comportamento']['sobrescrever']:
            if verificar_existencia_no_servidor(video_id):
                continue

        video_url = f"https://www.youtube.com/watch?v={video_id}"
        video_info = extrair_info_video(video_url)
        if not video_info:
            logging.error(f"Falha ao extrair informacoes do video {idx}")
            continue

        if processar_video(video_info, url_original):
            downloads_efetivos += 1
            if idx < total:
                delay = random.uniform(
                    DOWNLOADER['delays']['entre_videos_playlist']['minimo_segundos'],
                    DOWNLOADER['delays']['entre_videos_playlist']['maximo_segundos']
                )
                logging.info(f"Aguardando {delay:.2f}s antes do proximo video...")
                time.sleep(delay)

    return downloads_efetivos


# ============================================================================
# LOOP PRINCIPAL
# ============================================================================

def executar_downloads() -> None:
    links = ler_links_csv()
    total_links = len(links)

    if total_links == 0:
        logging.info("Nenhum link encontrado no CSV.")
        return

    logging.info(f"Total de links a processar: {total_links}")
    logging.info("=" * 70)

    for idx, url in enumerate(links, 1):
        logging.info(f"\n{'=' * 70}")
        logging.info(f"LINK [{idx}/{total_links}]: {url}")
        logging.info(f"{'=' * 70}")

        remover_linha_csv(url)
        salvar_checkpoint(url)

        try:
            houve_download = False

            # Tenta extrair ID da URL sem chamar yt-dlp
            if not is_playlist_ou_canal(url):
                video_id = extrair_video_id_da_url(url)
                if video_id and not DOWNLOADER['comportamento']['sobrescrever']:
                    if verificar_existencia_no_servidor(video_id):
                        continue

            # Normaliza URL de canal para apontar para aba /videos
            url_processada = normalizar_url_canal(url)

            info = extrair_info_video(url_processada)
            if not info:
                logging.error("Falha ao extrair informacoes do link.")
                registrar_rejeitado(url, "Erro ao extrair informacoes")
                continue

            tipo = identificar_tipo_url(info)
            logging.info(f"Tipo identificado: {tipo}")

            if tipo == 'video':
                houve_download = processar_video(info, url)
            else:
                downloads_efetivos = processar_playlist_ou_canal(info, url)
                houve_download = (downloads_efetivos > 0)

            # Delay entre links do CSV apenas se houve download efetivo
            if houve_download and idx < total_links:
                delay = random.uniform(
                    DOWNLOADER['delays']['entre_links_csv']['minimo_segundos'],
                    DOWNLOADER['delays']['entre_links_csv']['maximo_segundos']
                )
                logging.info(f"Aguardando {delay:.2f}s antes do proximo link...")
                time.sleep(delay)

        except Exception as e:
            logging.error(f"Erro critico ao processar link: {e}")
            registrar_rejeitado(url, f"Erro critico: {str(e)}")
            continue

    limpar_checkpoint()
    logging.info("\n" + "=" * 70)
    logging.info("PROCESSAMENTO CONCLUIDO")
    logging.info("=" * 70)


# ============================================================================
# MAIN
# ============================================================================

def main():
    configurar_logging()

    if not validar_ambiente():
        logging.error("Ambiente invalido. Abortando execucao.")
        sys.exit(1)

    validar_cookies()

    logging.info("\nConfiguracoes ativas:")
    logging.info(f"  Formato audio     : {DOWNLOADER['audio']['formato']}")
    logging.info(f"  Bitrate           : {DOWNLOADER['audio']['bitrate_kbps']} kbps")
    logging.info(f"  Sample rate       : {DOWNLOADER['audio']['sample_rate_hz']} Hz")
    logging.info(f"  Legendas          : {DOWNLOADER['legendas']['prioridade']}")
    logging.info(f"  Duracao min/max   : {DOWNLOADER['filtros']['duracao']['minima_segundos']}s / {DOWNLOADER['filtros']['duracao']['maxima_segundos']}s")
    logging.info(f"  Data upload       : {DOWNLOADER['filtros']['data_upload']['minima']} ate {DOWNLOADER['filtros']['data_upload']['maxima']}")
    logging.info(f"  Limite por fonte  : {DOWNLOADER['quantidade']['limit']}")
    logging.info(f"  Sobrescrever      : {DOWNLOADER['comportamento']['sobrescrever']}")
    logging.info(f"  Retries           : {DOWNLOADER['anti_bloqueio']['retries']}")
    logging.info(f"  Pausa rate limit  : {DOWNLOADER['anti_bloqueio']['pausa_rate_limit_minutos']} min")
    logging.info(f"  Cookies modo      : {DOWNLOADER['cookies']['modo']}")
    logging.info(f"  Cookies navegador : {DOWNLOADER['cookies']['navegadores']}")
    logging.info(f"  Transfer ativo    : {TRANSFER['ativo']}")
    logging.info(f"  Transfer destino  : {TRANSFER['ssh_host']}:{TRANSFER['destino_remoto']}")
    logging.info("")

    try:
        executar_downloads()
    except KeyboardInterrupt:
        logging.warning("Processo interrompido pelo usuario.")
        sys.exit(0)
    except Exception as e:
        logging.error(f"Erro fatal: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()