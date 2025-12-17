import requests
import urllib3
import os
from dotenv import load_dotenv
from src.logger import registrar_log

# Carrega as variáveis do .env
load_dotenv()

# Desativa avisos de SSL (apenas se sua rede tiver bloqueios)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

def enviar_notificacao(mensagem):
    """
    Envia a mensagem formatada em HTML para o Telegram.
    """
    # 1. Validação inicial
    if not TELEGRAM_TOKEN or not CHAT_ID:
        msg = "Token ou Chat ID não encontrados no arquivo .env"
        print(f"❌ {msg}")
        registrar_log(msg, "ERRO CRÍTICO")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    
    # 2. Montagem dos dados
    dados = {
        "chat_id": CHAT_ID,
        "text": mensagem,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    
    try:
        # 3. Envio da requisição (com timeout para não travar o bot)
        response = requests.post(url, data=dados, verify=False, timeout=10)
        
        if response.status_code == 200:
            registrar_log("Notificação enviada com sucesso para o Telegram.", "INFO")
        else:
            msg = f"Telegram recusou envio: {response.text}"
            print(f"❌ {msg}")
            registrar_log(msg, "ERRO API")
            
    except Exception as e:
        msg = f"Erro de conexão com Telegram: {e}"
        registrar_log(msg, "ERRO")
        print(f"❌ {msg}")