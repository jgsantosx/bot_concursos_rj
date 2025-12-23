import logging
import os
import asyncio 
import html
import traceback
import requests
from datetime import datetime
from dotenv import load_dotenv

# --- NOVOS IMPORTS PARA OS BOTÕES ---
from telegram import Update, ReplyKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, filters
from keep_alive import keep_alive

# --- IMPORTAÇÕES DA NOVA ARQUITETURA ---
from src.scraper import buscar_vagas, extrair_texto_da_pagina 
from src.historico import carregar_historico, salvar_no_historico, inicializar_banco
from src.logger import registrar_log
from src.inteligencia import analisar_edital_com_ia 
from src.notificador import enviar_telegram_formatado 
from config.settings import INTERVALO_HORAS, SALARIO_MINIMO

load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
MEU_CHAT_ID = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID")
if MEU_CHAT_ID:
    MEU_CHAT_ID = int(MEU_CHAT_ID)

logging.getLogger("httpx").setLevel(logging.WARNING)

# --- 🧠 MEMÓRIA DINÂMICA ---
CONFIG_GLOBAL = {
    "salario_minimo": SALARIO_MINIMO,
    "pausado": False, 
    "tempo_espera": 10, 
    "areas_interesse": [], 
    "ultima_verificacao": "Nunca",
    "lista_admins": [MEU_CHAT_ID] 
}

# --- 🚨 MANIPULADOR DE ERROS ---
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logging.error(msg="Exceção ao lidar com update:", exc_info=context.error)
    registrar_log(f"ERRO CRÍTICO NO BOT: {context.error}", "CRITICO")

    tb_list = traceback.format_exception(None, context.error, context.error.__traceback__)
    tb_string = "".join(tb_list)
    print(f"❌ ERRO CRÍTICO CAPTURADO: {context.error}")

    message = (
        f"⚠️ <b>ERRO CRÍTICO DETECTADO</b> ⚠️\n\n"
        f"<pre>{html.escape(tb_string[-3500:])}</pre>"
    )

    if MEU_CHAT_ID:
        try:
            await context.bot.send_message(
                chat_id=MEU_CHAT_ID, 
                text=message, 
                parse_mode=ParseMode.HTML
            )
        except:
            print("Erro ao enviar log para o Telegram.")

# --- 💓 AUTO-PING ---
async def auto_ping(context: ContextTypes.DEFAULT_TYPE):
    url = os.getenv("RENDER_EXTERNAL_URL") 
    hora = datetime.now().strftime("%H:%M:%S")
    if not url: return

    try:
        requests.get(url, timeout=10)
    except Exception as e:
        print(f"[{hora}] ⚠️ Auto-Ping falhou: {e}")

# --- 🎛️ NOVO: FUNÇÕES DO MENU DE BOTÕES ---

async def abrir_menu_principal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostra os botões fixos no teclado do usuário"""
    if update.effective_chat.id != MEU_CHAT_ID: return

    # Layout dos botões (Texto exato que será enviado)
    teclado = [
        ["🔎 Buscar Agora 🚀"],
        ["⚙️ Status/Config", "⏯️ Pausar/Retomar"],
        ["💰 Definir Salário", "🎯 Definir Áreas"],
        ["❓ Ajuda"]
    ]
    
    markup = ReplyKeyboardMarkup(teclado, resize_keyboard=True, one_time_keyboard=False)
    
    await update.message.reply_text(
        "🎛️ **Painel de Controle**\nUse os botões abaixo para comandar o bot:", 
        reply_markup=markup,
        parse_mode="Markdown"
    )

async def processar_botoes_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ouve o clique nos botões e executa a ação correspondente"""
    if update.effective_chat.id != MEU_CHAT_ID: return
    
    texto = update.message.text
    
    if "Buscar Agora" in texto:
        await comando_buscar_agora(update, context)
        
    elif "Status" in texto:
        await ver_config(update, context)
        
    elif "Pausar/Retomar" in texto:
        # Lógica inteligente: inverte o estado atual
        if CONFIG_GLOBAL['pausado']:
            await continuar_bot(update, context)
        else:
            await pausar_bot(update, context)
            
    elif "Ajuda" in texto:
        await ajuda(update, context)
        
    elif "Salário" in texto:
        await update.message.reply_text("💡 Para mudar o salário, digite o comando:\n`/salario 5000`", parse_mode="Markdown")
        
    elif "Áreas" in texto:
        await update.message.reply_text("💡 Para mudar áreas, digite o comando:\n`/areas ti, adm, fiscal`", parse_mode="Markdown")

# --- COMANDOS ANTIGOS (Mantidos) ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await update.message.reply_text("🤖 <b>BOT ONLINE (V7.2 - Com Botões)</b>", parse_mode="HTML")
    # Agora abre o menu ao iniciar
    await abrir_menu_principal(update, context)

async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    msg = (
        "🤖 <b>COMANDOS</b>\n\n"
        "🎯 <b>Filtros:</b>\n"
        "🔸 <code>/salario 5000</code>\n"
        "🔸 <code>/areas ti, adm</code>\n"
        "🔸 <code>/limpar_areas</code>\n\n"
        "⚙️ <b>Controle:</b>\n"
        "🔹 <code>/buscar</code> (Forçar busca)\n"
        "🔹 <code>/continuar</code> (Ligar Auto)\n"
        "🔹 <code>/pausar</code> (Parar)\n"
        "🔹 <code>/config</code> (Ver Status)"
    )
    await update.message.reply_text(msg, parse_mode="HTML")

async def ver_config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    
    areas_txt = ", ".join(CONFIG_GLOBAL['areas_interesse']) if CONFIG_GLOBAL['areas_interesse'] else "Todas (Sem filtro)"
    status_bot = "🛑 PAUSADO" if CONFIG_GLOBAL['pausado'] else "🟢 AUTO"
    
    msg = (
        f"⚙️ <b>STATUS DO SISTEMA:</b>\n\n"
        f"📡 <b>Estado:</b> {status_bot}\n"
        f"🕒 <b>Última Busca:</b> {CONFIG_GLOBAL['ultima_verificacao']}\n"
        f"💰 <b>Filtro R$:</b> {CONFIG_GLOBAL['salario_minimo']:.2f}\n"
        f"⏱️ <b>Delay IA:</b> {CONFIG_GLOBAL['tempo_espera']}s\n"
        f"🎯 <b>Filtro Área:</b> {areas_txt}"
    )
    await update.message.reply_text(msg, parse_mode="HTML")

async def definir_areas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    texto_areas = " ".join(context.args)
    if not texto_areas:
        await update.message.reply_text("❌ Use: <code>/areas ti, adm</code>", parse_mode="HTML")
        return
    lista_areas = [area.strip() for area in texto_areas.split(",") if area.strip()]
    CONFIG_GLOBAL['areas_interesse'] = lista_areas
    await update.message.reply_text(f"✅ Áreas definidas para IA: {', '.join(lista_areas)}", parse_mode="HTML")

async def limpar_areas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    CONFIG_GLOBAL['areas_interesse'] = []
    await update.message.reply_text("🔄 Filtro removido. A IA analisará TUDO.", parse_mode="HTML")

async def definir_salario(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    try:
        novo_valor = float(context.args[0])
        CONFIG_GLOBAL['salario_minimo'] = novo_valor
        await update.message.reply_text(f"✅ Mínimo: R$ {novo_valor:.2f}", parse_mode="HTML")
    except: await update.message.reply_text("❌ Erro no número.", parse_mode="HTML")

async def pausar_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    CONFIG_GLOBAL['pausado'] = True
    await update.message.reply_text("🛑 <b>PAUSADO!</b>\nO bot vai parar após a análise atual.", parse_mode="HTML")

async def continuar_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    CONFIG_GLOBAL['pausado'] = False
    await update.message.reply_text("🟢 <b>RETOMADO!</b>\nBuscas automáticas reativadas.", parse_mode="HTML")

async def comando_buscar_agora(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await update.message.reply_text("🔎 <b>Iniciando busca manual...</b>", parse_mode="HTML")
    context.application.create_task(core_tarefa_vagas(context))

# --- MOTOR PRINCIPAL ---

async def job_verificar_vagas(context: ContextTypes.DEFAULT_TYPE):
    if CONFIG_GLOBAL['pausado']: return 
    await core_tarefa_vagas(context)

async def core_tarefa_vagas(context: ContextTypes.DEFAULT_TYPE):
    hora_atual = datetime.now().strftime("%H:%M:%S")
    print(f"\n[{hora_atual}] 🔎 INICIANDO VARREDURA...")
    registrar_log("Executando tarefa.", "SISTEMA")
    
    CONFIG_GLOBAL['ultima_verificacao'] = datetime.now().strftime("%d/%m %H:%M:%S")
    
    try:
        todas_vagas = buscar_vagas()
        
        links_ja_enviados = carregar_historico()
        vagas_candidatas = [v for v in todas_vagas if v['link'] not in links_ja_enviados]
        
        if not vagas_candidatas:
            print(f"[{hora_atual}] 💤 Nada novo no front.")
            return

        print(f"[{hora_atual}] 🔥 {len(vagas_candidatas)} Novas oportunidades. Iniciando análise IA...")

        LIMITE_ANALISE = 20 
        
        for i, vaga in enumerate(vagas_candidatas[:LIMITE_ANALISE]):
            
            if CONFIG_GLOBAL['pausado']:
                print("🛑 Pausa solicitada pelo usuário.")
                break

            titulo = vaga['titulo']
            link = vaga['link']
            
            print(f"   🤖 Analisando ({i+1}): {titulo[:30]}...")

            # Scraper V7.1: Texto HTML + PDF
            texto_pagina = extrair_texto_da_pagina(link)
            
            if texto_pagina:
                dados_ia = analisar_edital_com_ia(texto_pagina, CONFIG_GLOBAL['areas_interesse'])
                
                salario_ia = dados_ia.get("salario_valor", 0)
                match_area = dados_ia.get("tem_match_area", True)
                limite_minimo = CONFIG_GLOBAL['salario_minimo']
                
                aprovado_salario = (salario_ia == 0) or (salario_ia >= limite_minimo)
                
                if match_area and aprovado_salario:
                    print(f"      ✅ VAGA APROVADA! Enviando...")
                    enviar_telegram_formatado(titulo, link, dados_ia)
                    salvar_no_historico(link)
                else:
                    motivo = "Área Incompatível" if not match_area else "Salário Baixo"
                    print(f"      ❌ Rejeitado pela IA: {motivo}")
                    salvar_no_historico(link)

            else:
                print("      ⚠️ Erro ao ler página. Pulando.")
            
            tempo = CONFIG_GLOBAL['tempo_espera']
            if i < len(vagas_candidatas) - 1:
                await asyncio.sleep(tempo)

        print(f"[{hora_atual}] 🏁 Ciclo finalizado.")

    except Exception as e:
        registrar_log(f"Erro Crítico Core: {e}", "CRÍTICO")
        print(f"❌ ERRO: {e}")

# --- INICIALIZAÇÃO ---
if __name__ == '__main__':
    keep_alive()
    inicializar_banco()
    
    application = ApplicationBuilder().token(TOKEN).build()
    application.add_error_handler(error_handler)
    
    # Comandos (Barras)
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('buscar', comando_buscar_agora))
    application.add_handler(CommandHandler('ajuda', ajuda))
    application.add_handler(CommandHandler('salario', definir_salario))
    application.add_handler(CommandHandler('pausar', pausar_bot))
    application.add_handler(CommandHandler('continuar', continuar_bot))
    application.add_handler(CommandHandler('config', ver_config))
    application.add_handler(CommandHandler('areas', definir_areas))
    application.add_handler(CommandHandler('limpar_areas', limpar_areas))
    
    # NOVO: Handler para ler o texto dos Botões do Menu
    # Ele pega qualquer texto que NÃO seja um comando (/)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, processar_botoes_menu))

    job_queue = application.job_queue
    segundos = INTERVALO_HORAS * 3600
    job_queue.run_repeating(job_verificar_vagas, interval=segundos, first=30)
    job_queue.run_repeating(auto_ping, interval=600, first=60)
    
    print("🤖 Bot V7.2 Iniciado (Leitura PDF + Menu Interativo)!")
    
    application.run_polling()