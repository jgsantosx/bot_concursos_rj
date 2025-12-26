from telegram import ReplyKeyboardMarkup, KeyboardButton

def obter_teclado_principal():
    """Retorna o teclado fixo (fica no lugar de digitar)"""
    teclado = [
        ["🔎 Buscar Agora 🚀"],
        ["⚙️ Ver Status", "⏯️ Pausar/Retomar"],
        ["💰 Mudar Salário", "🎯 Mudar Áreas"],
        ["❓ Ajuda"]
    ]
    # resize_keyboard=True faz os botões ficarem com tamanho bom
    return ReplyKeyboardMarkup(teclado, resize_keyboard=True)

def obter_texto_status(config):
    areas_txt = ", ".join(config['areas_interesse']) if config['areas_interesse'] else "Todas"
    status_bot = "🛑 PAUSADO" if config['pausado'] else "🟢 ATIVO"
    
    return (
        f"⚙️ <b>STATUS DO SISTEMA:</b>\n\n"
        f"📡 <b>Estado:</b> {status_bot}\n"
        f"🕒 <b>Última Busca:</b> {config['ultima_verificacao']}\n"
        f"💰 <b>Filtro R$:</b> {config['salario_minimo']:.2f}\n"
        f"🎯 <b>Áreas:</b> {areas_txt}"
    )

def obter_texto_ajuda():
    return (
        "🤖 <b>AJUDA RÁPIDA</b>\n\n"
        "Use os botões abaixo para controlar.\n"
        "Para definir valores, digite:\n\n"
        "• <code>/salario 5000</code>\n"
        "• <code>/areas ti, fiscal</code>\n"
        "• <code>/limpar_areas</code>"
    )