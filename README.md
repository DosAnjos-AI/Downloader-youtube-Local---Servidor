# katube-2026-downloader

Pipeline de download de áudios do YouTube para geração de datasets de STT/TTS.
Baixa áudios e legendas em português, transfere automaticamente para servidor AWS via rsync.

---

## Estrutura do Projeto

```
katube-2026-downloader/
├── config.py                        # Configuracoes do projeto
├── requirements.txt                 # Dependencias Python
├── src/
│   └── downloader.py               # Modulo de download
├── arquivos/
│   └── links_download/
│       ├── links.csv               # URLs a processar (entrada)
│       ├── download_sucesso.txt    # Log de URLs concluidas
│       ├── download_rejeitado.txt  # Log de URLs rejeitadas
│       └── output.log              # Log de execucao
└── tmp/
    └── audios/                     # Area temporaria local (limpa apos rsync)
```

---

## Requisitos

### Python

```bash
pip install -r requirements.txt
```

### Sistema

**ffmpeg** — obrigatorio para conversao de audio (flac, mp3, wav, etc.):

```bash
sudo apt install ffmpeg
```

**rsync** — obrigatorio para transferencia ao servidor:

```bash
# verificar se ja esta instalado
rsync --version

# instalar se necessario
sudo apt install rsync
```

---

## Configuracao SSH

A comunicacao com o servidor AWS e feita via SSH sem expor credenciais no codigo.
Toda a configuracao fica em `~/.ssh/config` na sua maquina local.

### 1. Editar o arquivo SSH config

```bash
nano ~/.ssh/config
```

Adicione o bloco abaixo, substituindo os valores pelos seus:

```
Host katube-aws
    HostName ec2-XX-XX-XX-XX.compute-1.amazonaws.com
    User ubuntu
    IdentityFile "/caminho/para/sua-chave.pem"
```

> O `IdentityFile` deve usar caminho absoluto com aspas se houver espacos no caminho.

### 2. Testar a conexao

```bash
ssh katube-aws "hostname"
```

Deve retornar o hostname interno do servidor (ex: `ip-172-31-78-16`).

### 3. Testar o rsync

```bash
mkdir -p /tmp/teste-rsync
echo "teste" > /tmp/teste-rsync/arquivo.txt
rsync -avz -e "ssh" /tmp/teste-rsync/ katube-aws:/home/ubuntu/katube-2026-downloader/arquivos/audios/
```

---

## Configuracao do Projeto

Todas as opcoes estao em `config.py` na raiz do projeto.

### Cookies (anti-bloqueio do YouTube)

O sistema usa cookies do navegador automaticamente. O Firefox deve estar **fechado** durante a execucao.

```python
'cookies': {
    'modo': 'browser',          # 'browser' | 'arquivo' | 'nenhum'
    'navegadores': ['firefox', 'chrome'],  # ordem de tentativa
},
```

### Audio

```python
'audio': {
    'formato': 'flac',          # 'flac', 'mp3', 'wav', 'm4a', 'opus'
    'bitrate_kbps': 0,          # 0 = melhor qualidade disponivel
    'sample_rate_hz': 24000,    # 0 = taxa original do video
},
```

### Legendas

```python
'legendas': {
    'ativar': True,             # False = nao baixa legendas
    'obrigatoria': False,       # True = rejeita video sem legenda (requer ativar=True)
    'prioridade': [
        'pt-BR-manual',
        'pt-BR-auto',
        'pt-manual',
        'pt-auto',
    ],
},
```

### Filtros

```python
'filtros': {
    'duracao': {
        'minima_segundos': 2,
        'maxima_segundos': 360000,
    },
    'data_upload': {
        'minima': '0',          # formato DD-MM-AAAA ou '0' para sem filtro
        'maxima': '0',
    },
},
```

### Anti-bloqueio

```python
'anti_bloqueio': {
    'retries': 5,
    'pausa_rate_limit_minutos': 30,
    'validar_cookies_inicio': True,
},

'delays': {
    'entre_links_csv': {
        'minimo_segundos': 15,
        'maximo_segundos': 30,
    },
    'entre_videos_playlist': {
        'minimo_segundos': 10,
        'maximo_segundos': 20,
    },
},
```

### Transferencia para o servidor

```python
TRANSFER = {
    'ativo': True,
    'ssh_host': 'katube-aws',           # alias do ~/.ssh/config
    'destino_remoto': '/home/ubuntu/katube-2026-downloader/arquivos/audios',
    'pasta_local_tmp': 'tmp/audios',
    'limpar_apos_transferencia': True,  # False = mantem arquivos em tmp/ apos rsync
}
```

---

## Arquivo de Entrada (links.csv)

O arquivo `arquivos/links_download/links.csv` deve ter o header `url_link`.
Aceita videos individuais, playlists e canais:

```csv
url_link
https://www.youtube.com/watch?v=VIDEO_ID
https://www.youtube.com/playlist?list=PLAYLIST_ID
https://www.youtube.com/@canal
```

---

## Execucao

### Rodar normalmente (saida no terminal)

```bash
python src/downloader.py
```

### Rodar com log em arquivo e saida no terminal simultaneamente

```bash
python src/downloader.py 2>&1 | tee output.log
```

### Rodar em background (pode fechar o terminal)

```bash
nohup python src/downloader.py > output.log 2>&1 &
```

---

## Fluxo de Processamento

```
links.csv
    |
    v
Verifica se video ja existe no servidor (SSH)
    |
    +-- ja existe --> pula (sem download, sem delay)
    |
    v
Extrai informacoes do video (yt-dlp)
    |
    v
Aplica filtros (duracao, data de upload)
    |
    v
Baixa legenda (se ativar=True)
    |
    v
Baixa audio (formato configurado)
    |
    v
Salva metadata JSON
    |
    v
Transfere para servidor via rsync
    |
    v
Remove arquivos de tmp/ (se limpar_apos_transferencia=True)
```

---

## Saida no Servidor

Cada video gera uma pasta com seu ID no destino remoto:

```
/home/ubuntu/katube-2026-downloader/arquivos/audios/
└── VIDEO_ID/
    ├── VIDEO_ID.flac
    ├── auto_VIDEO_ID.txt      # legenda automatica (se disponivel)
    └── metadata_VIDEO_ID.json
```

### Estrutura do metadata JSON

```json
{
  "video_id": "VIDEO_ID",
  "titulo": "Titulo do Video",
  "url_original": "https://www.youtube.com/watch?v=VIDEO_ID",
  "duracao_segundos": 218,
  "upload_date": "13-12-2013",
  "download_date": "20-02-2026",
  "legenda": {
    "tipo": "auto",
    "idioma": "pt-BR",
    "formato_original": "vtt"
  }
}
```
