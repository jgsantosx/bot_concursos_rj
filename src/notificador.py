import requests
import urllib3
import os
from dotenv import load_dotenv
from src.logger import registrar_log

# Carrega as variáveis do .env
load_dotenv()

# Desativa avisos de SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Tenta pegar as variaveis com nomes comuns para evitar erro
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
# Aceita tanto CHAT_ID quanto TELEGRAM_CHAT_ID do seu .env
CHAT_ID = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID")

def enviar_telegram_formatado(titulo, link_original, dados_ia):
    """
    Envia uma mensagem rica com formatação HTML e botões interativos.
    Recebe o dicionário processado pela IA.
    """
    # 1. Validação inicial
    if not TELEGRAM_TOKEN or not CHAT_ID:
        msg = "ERRO: Token ou Chat ID não configurados no .env"
        print(f"❌ {msg}")
        registrar_log(msg, "ERRO CRÍTICO")
        return

    # 2. Lógica do Botão Principal (Link da Banca vs Link da Notícia)
    link_botao = dados_ia.get('link_inscricao')
    texto_botao = "📝 Inscrever-se na Banca"
    
    # Se a IA não achou o link da banca, usamos o link da notícia mesmo
    if not link_botao:
        link_botao = link_original
        texto_botao = "🔗 Ler Edital / Notícia"

    # 3. Formatação do Salário (Padrão R$ 1.200,00)
    valor_float = dados_ia.get('salario_valor', 0)
    try:
        # Truque para formatar BRL: inverte ponto e vírgula
        salario_fmt = f"{valor_float:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except:
        salario_fmt = "0,00"

    # 4. Extração de novos campos (Banca e Datas)
    inicio = dados_ia.get('inicio_inscricao', 'Ver edital')
    fim = dados_ia.get('fim_inscricao', 'Ver edital')
    banca = dados_ia.get('banca_organizadora', 'Não informada')

    # 5. Montagem da Mensagem HTML
    # O Telegram suporta tags como <b>, <i>, <a href>
    mensagem = f"""
<b>🎯 NOVA OPORTUNIDADE ENCONTRADA!</b>

<b>📚 {titulo}</b>
🏛️ <b>Banca:</b> {banca}

💰 <b>Salário Base:</b> R$ {salario_fmt}

🗓️ <b>Cronograma:</b>
🟢 <b>Início:</b> {inicio}
🔴 <b>Fim:</b> {fim}
📝 <b>Prova:</b> {dados_ia.get('data_prova', 'A definir')}

🎁 <b>Benefícios & Auxílios:</b>
<i>{dados_ia.get('beneficios', 'Não informado/Ver edital')}</i>

🧠 <b>Resumo Rápido:</b>
{dados_ia.get('resumo', 'Sem resumo disponível.')}

<a href="{link_original}">🔗 Fonte Original</a>
"""

    # 6. Configuração dos Botões Inline (Atualizado!)
    keyboard = {
        "inline_keyboard": [
            # Linha 1: Botão do Link (Site ou Banca) - Mantido
            [{"text": texto_botao, "url": link_botao}],
            
            # Linha 2: Botão Novo (Voltar ao Menu) - Adicionado
            [{"text": "🔙 Abrir Painel de Controle", "callback_data": "abrir_menu_principal"}]
        ]
    }

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    
    payload = {
        "chat_id": CHAT_ID,
        "text": mensagem,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": keyboard # Aqui vai o teclado com 2 botões
    }
    
    try:
        # Envio usando JSON (obrigatório para botões complexos)
        response = requests.post(url, json=payload, verify=False, timeout=15)
        
        if response.status_code == 200:
            registrar_log(f"Notificação enviada: {titulo[:30]}...", "SUCESSO")
        else:
            msg = f"Telegram recusou envio (Erro {response.status_code}): {response.text}"
            print(f"❌ {msg}")
            registrar_log(msg, "ERRO API")
            
    except Exception as e:
        msg = f"Erro de conexão com Telegram: {e}"
        registrar_log(msg, "ERRO")
        print(f"❌ {msg}")