from pathlib import Path

# ============================================================================
# DIRETORIO RAIZ DO PROJETO
# ============================================================================
PROJECT_ROOT = Path(__file__).resolve().parent


# ============================================================================
# BLOCO MASTER - Controle de Modulos Ativos
# ============================================================================
# True = modulo sera executado | False = modulo sera ignorado
MASTER = {
    'downloader': True,
}


# ============================================================================
# BLOCO 00 - DOWNLOADER
# ============================================================================
DOWNLOADER = {

    # ------------------------------------------------------------------------
    # Controle de Quantidade
    # ------------------------------------------------------------------------
    'quantidade': {
        # Limite de videos por playlist/canal
        # 0 = baixa todos | N = baixa no maximo N videos de cada fonte
        'limit': 0,
    },

    # ------------------------------------------------------------------------
    # Qualidade do Audio
    # ------------------------------------------------------------------------
    'audio': {
        # Formato de saida: "mp3", "wav", "m4a", "flac", "opus"
        # Recomendado: "flac" (melhor qualidade) ou "mp3" (menor tamanho)
        'formato': 'flac',

        # Taxa de bits em kbps
        # 0 = melhor qualidade disponivel (recomendado)
        # Ignorado para flac e wav (sem perda)
        'bitrate_kbps': 0,

        # Taxa de amostragem em Hz
        # 0 = usa a taxa original do video (recomendado)
        # Valores comuns: 22050, 44100 (CD), 48000 (padrao YouTube)
        'sample_rate_hz': 24000,
    },

    # ------------------------------------------------------------------------
    # Legendas
    # ------------------------------------------------------------------------
    'legendas': {
        # Ativa ou desativa o download de legendas
        # False = nao tenta baixar legendas (ignora os campos abaixo)
        # True  = tenta baixar legendas conforme prioridades
        'ativar': False,

        # Relevante apenas quando ativar=True
        # False = baixa audio mesmo sem legenda disponivel
        # True  = rejeita video se nenhuma legenda for encontrada
        'obrigatoria': False,

        # Ordem de prioridade de tentativa de legenda
        # Formato: 'idioma-tipo' onde tipo = 'manual' ou 'auto'
        # Se obrigatoria=True e nenhuma for encontrada, o video e REJEITADO
        'prioridade': [
            'pt-BR-manual',
            'pt-BR-auto',
            'pt-manual',
            'pt-auto',
        ],
    },

    # ------------------------------------------------------------------------
    # Filtros de Selecao de Videos
    # ------------------------------------------------------------------------
    'filtros': {
        'duracao': {
            # Duracao minima em segundos (videos mais curtos sao rejeitados)
            'minima_segundos': 2,
            # Duracao maxima em segundos (videos mais longos sao rejeitados)
            'maxima_segundos': 360000,
        },

        'data_upload': {
            # Data minima de upload no formato DD-MM-AAAA
            # '0' = sem filtro (aceita qualquer data)
            'minima': '0',
            # Data maxima de upload no formato DD-MM-AAAA
            # '0' = sem filtro (aceita ate hoje)
            'maxima': '0',
        },
    },

    # ------------------------------------------------------------------------
    # Anti-Bloqueio
    # ------------------------------------------------------------------------
    'anti_bloqueio': {
        # Numero de tentativas em caso de falha de rede
        'retries': 3,

        # Minutos de pausa ao detectar rate limit (erro 429)
        # Recomendado: minimo 30 minutos para IP residencial
        'pausa_rate_limit_minutos': 45,

        # Validar cookies antes de iniciar os downloads
        # True = faz uma requisicao de teste no inicio
        # False = pula a validacao (mais rapido para iniciar)
        'validar_cookies_inicio': True,
    },

    # ------------------------------------------------------------------------
    # Cookies (autenticacao anti-bot)
    # ------------------------------------------------------------------------
    # ATENCAO: ao usar modo 'browser', o Firefox deve estar FECHADO
    # O yt-dlp le o banco de dados SQLite do Firefox diretamente,
    # e o arquivo fica bloqueado enquanto o navegador esta aberto.
    'cookies': {
        # Modo de autenticacao:
        # 'browser'  = extrai cookies automaticamente do navegador (recomendado)
        # 'arquivo'  = usa arquivo cookies.txt na raiz do projeto (manual)
        # 'nenhum'   = sem cookies (maior chance de bloqueio)
        'modo': 'nenhum',

        # Ordem de tentativa dos navegadores (usado apenas se modo='browser')
        # Suportados pelo yt-dlp no Linux: firefox, chrome, chromium, brave, opera
        'navegadores': ['firefox', 'chrome'],
    },

    # ------------------------------------------------------------------------
    # Delays entre Downloads (anti-bloqueio)
    # ------------------------------------------------------------------------
    'delays': {
        # Delay entre cada URL do CSV (video, playlist ou canal)
        # Aplicado apenas apos downloads efetivos (nao em videos ja existentes)
        'entre_links_csv': {
            'minimo_segundos': 8,
            'maximo_segundos': 20,
        },

        # Delay entre videos dentro de playlists/canais
        'entre_videos_playlist': {
            'minimo_segundos': 3,
            'maximo_segundos': 15,
        },
    },

    # ------------------------------------------------------------------------
    # Comportamento Geral
    # ------------------------------------------------------------------------
    'comportamento': {
        # False = pula videos ja baixados (verifica se pasta {video_id} existe)
        # True  = re-baixa mesmo que ja exista
        'sobrescrever': False,
    },
}


# ============================================================================
# BLOCO TRANSFER - Transferencia para Servidor AWS
# ============================================================================
# Prerequisito: configurar ~/.ssh/config com o alias abaixo.
#
# Exemplo de entrada no ~/.ssh/config:
#
#   Host katube-aws
#       HostName IP_DO_SERVIDOR
#       User ubuntu
#       IdentityFile ~/.ssh/sua-chave.pem
#
# Com isso, nenhuma credencial fica exposta neste arquivo.
# ============================================================================
TRANSFER = {
    # Ativa ou desativa a transferencia automatica apos cada download
    # False = util para testes locais sem enviar ao servidor
    'ativo': True,

    # Alias definido no ~/.ssh/config
    # Nenhuma credencial deve ser colocada aqui
    'ssh_host': 'katube-aws',

    # Caminho de destino no servidor remoto (onde os audios serao salvos)
    'destino_remoto': '/home/ubuntu/audios_novos_katube/downloader2',

    # Caminho da pasta no servidor onde ficam os JSONs de controle
    # O sistema verifica se {video_id}.json existe nesta pasta antes de baixar
    # Nao ha subpastas - verificacao direta na pasta informada
    'pasta_verificacao_json': '/home/ubuntu/katube2026/dataset/historico_dataset',

    # Pasta temporaria local onde os audios ficam antes da transferencia
    # Relativo a PROJECT_ROOT
    'pasta_local_tmp': 'tmp/audios',

    # Remove arquivos locais de tmp/ apos transferencia bem-sucedida
    # True  = limpa automaticamente (recomendado para economizar disco)
    # False = mantem os arquivos em tmp/ mesmo apos o rsync (util para debug)
    'limpar_apos_transferencia': True,
}
