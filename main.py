import logging
import os
import asyncio 
import requests
from datetime import datetime
from dotenv import load_dotenv

# --- IMPORTS DO TELEGRAM ---
from telegram import Update, ForceReply 
from telegram.constants import ParseMode
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters
from keep_alive import keep_alive

# --- IMPORTAÇÕES DO PROJETO ---
from src.scraper import buscar_vagas, extrair_texto_da_pagina 
from src.scraper_extra import buscar_vagas_extra 
from src.historico import carregar_historico, salvar_no_historico, inicializar_banco
from src.logger import registrar_log
from src.inteligencia import analisar_edital_com_ia 
from src.notificador import enviar_telegram_formatado 
from src.menu import obter_teclado_principal, obter_texto_status, obter_texto_ajuda
from config.settings import INTERVALO_HORAS, SALARIO_MINIMO

load_dotenv()

# --- CONFIGURAÇÕES ---
TOKEN = os.getenv("TELEGRAM_TOKEN")
if TOKEN: TOKEN = TOKEN.strip()

MEU_CHAT_ID = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID")
if MEU_CHAT_ID: MEU_CHAT_ID = int(MEU_CHAT_ID)

# Configuração de Logs (Silencia logs desnecessários de bibliotecas)
logging.getLogger("httpx").setLevel(logging.WARNING)

# --- 🧠 ESTADO GLOBAL ---
CONFIG_GLOBAL = {
    "salario_minimo": SALARIO_MINIMO,
    "pausado": False, 
    "tempo_espera": 45,  # V8.3 (Seguro para API Grátis)
    "areas_interesse": [], 
    "ultima_verificacao": "Nunca",
    "lista_admins": [MEU_CHAT_ID] 
}

# --- 🚨 ERROR HANDLER ---
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    registrar_log(f"ERRO CRÍTICO: {context.error}", "CRITICO")
    print(f"❌ ERRO: {context.error}")

# --- 📱 LÓGICA DE INTERAÇÃO ---

async def enviar_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Envia o teclado fixo para o usuário"""
    if update.effective_chat.id != MEU_CHAT_ID: return
    markup = obter_teclado_principal()
    
    # Se for chamado pelo botão inline, responde a ele primeiro
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.message.reply_text("🤖 <b>Painel Aberto!</b> 👇", reply_markup=markup, parse_mode="HTML")
    else:
        await update.message.reply_text("🤖 <b>Painel de Controle</b>", reply_markup=markup, parse_mode="HTML")

# 👇 Ouve o clique no botão "Abrir Painel" da notificação
async def manipular_clique_notificacao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.data == "abrir_menu_principal":
        await enviar_menu(update, context)

async def processar_botoes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lê o texto do botão clicado OU a resposta do usuário"""
    if update.effective_chat.id != MEU_CHAT_ID: return
    
    texto = update.message.text
    
    # 1. ForceReply (Respostas do Usuário)
    if update.message.reply_to_message:
        pergunta = update.message.reply_to_message.text
        if "Qual o valor" in pergunta:
            try:
                novo = float(texto.replace("R$", "").replace(".", "").replace(",", ".").strip())
                CONFIG_GLOBAL['salario_minimo'] = novo
                await update.message.reply_text(f"✅ Salário atualizado: <b>R$ {novo:.2f}</b>", parse_mode="HTML")
            except: await update.message.reply_text("❌ Número inválido.")
            return

        elif "Quais as áreas" in pergunta:
            lista = [a.strip() for a in texto.split(",") if a.strip()]
            CONFIG_GLOBAL['areas_interesse'] = lista
            await update.message.reply_text(f"✅ Áreas atualizadas: <b>{lista}</b>", parse_mode="HTML")
            return

    # 2. Botões do Menu
    if "Buscar Agora" in texto:
        await update.message.reply_text("🔎 <b>Iniciando varredura...</b>", parse_mode="HTML")
        context.application.create_task(core_tarefa_vagas(context))

    elif "Ver Status" in texto:
        msg = obter_texto_status(CONFIG_GLOBAL)
        await update.message.reply_text(msg, parse_mode="HTML")

    elif "Pausar" in texto:
        CONFIG_GLOBAL['pausado'] = not CONFIG_GLOBAL['pausado']
        estado = "🛑 PAUSADO" if CONFIG_GLOBAL['pausado'] else "🟢 RETOMADO"
        await update.message.reply_text(f"Comando recebido: {estado}!")

    elif "Ajuda" in texto:
        msg = obter_texto_ajuda()
        await update.message.reply_text(msg, parse_mode="HTML")

    elif "Mudar Salário" in texto:
        await update.message.reply_text("💰 <b>Qual o valor?</b>", reply_markup=ForceReply(selective=True), parse_mode="HTML")
        
    elif "Mudar Áreas" in texto:
        await update.message.reply_text("🎯 <b>Quais as áreas?</b>", reply_markup=ForceReply(selective=True), parse_mode="HTML")

# --- COMANDOS AUXILIARES ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await enviar_menu(update, context)

async def limpar_areas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    CONFIG_GLOBAL['areas_interesse'] = []
    await update.message.reply_text("🌍 Filtro de áreas removido.")

# --- CORE ---
async def job_verificar_vagas(context: ContextTypes.DEFAULT_TYPE):
    if CONFIG_GLOBAL['pausado']: return 
    await core_tarefa_vagas(context)

async def core_tarefa_vagas(context: ContextTypes.DEFAULT_TYPE):
    hora_atual = datetime.now().strftime("%H:%M:%S")
    print(f"\n[{hora_atual}] 🔎 INICIANDO VARREDURA...")
    registrar_log("Varredura iniciada.", "SISTEMA")
    CONFIG_GLOBAL['ultima_verificacao'] = datetime.now().strftime("%d/%m %H:%M:%S")
    
    try:
        vagas = buscar_vagas()
        try: vagas += buscar_vagas_extra()
        except: pass
        
        hist = carregar_historico()
        novas = [v for v in vagas if v['link'] not in hist]
        
        if not novas:
            print(f"[{hora_atual}] 💤 Nada novo.")
            return

        print(f"🔥 {len(novas)} Novas oportunidades...")

        # V8.3: Limite de 5 para não travar a IA
        for i, vaga in enumerate(novas[:5]):
            if CONFIG_GLOBAL['pausado']: break

            print(f"   🤖 Analisando ({i+1}): {vaga['titulo'][:30]}...")
            texto = extrair_texto_da_pagina(vaga['link'])
            
            if texto:
                dados = analisar_edital_com_ia(texto, CONFIG_GLOBAL['areas_interesse'])
                salario_ok = (dados.get("salario_valor", 0) >= CONFIG_GLOBAL['salario_minimo']) or (dados.get("salario_valor", 0) == 0)
                
                if dados.get("tem_match_area", True) and salario_ok:
                    print(f"      ✅ APROVADA!")
                    enviar_telegram_formatado(vaga['titulo'], vaga['link'], dados)
                    salvar_no_historico(vaga['link'])
                else:
                    print(f"      ❌ REJEITADA.")
                    salvar_no_historico(vaga['link'])
            else:
                print("      ⚠️ Erro leitura.")
            
            # V8.3: Espera 45s para não dar erro 429
            await asyncio.sleep(CONFIG_GLOBAL['tempo_espera'])

    except Exception as e:
        registrar_log(f"Erro Core: {e}", "CRÍTICO")
        print(f"❌ ERRO: {e}")

async def auto_ping(context: ContextTypes.DEFAULT_TYPE):
    url = os.getenv("RENDER_EXTERNAL_URL") 
    if url: requests.get(url, timeout=10)

# --- START (V8.5 - LIMPO E SILENCIOSO) ---
if __name__ == '__main__':
    keep_alive()
    inicializar_banco()
    
    # 🔥 NOVO: Silencia os avisos chatos do agendador
    logging.getLogger("apscheduler").setLevel(logging.ERROR)
    
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_error_handler(error_handler)
    
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('menu', enviar_menu))
    app.add_handler(CommandHandler('limpar_areas', limpar_areas))
    
    # Handlers de Interação
    app.add_handler(CallbackQueryHandler(manipular_clique_notificacao))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, processar_botoes))

    # Agendamento
    app.job_queue.run_repeating(job_verificar_vagas, interval=INTERVALO_HORAS * 3600, first=30)
    app.job_queue.run_repeating(auto_ping, interval=600, first=60)
    
    print("🤖 Bot V8.5 Iniciado (Limpo e Silencioso)!")
    print("👉 Pressione Ctrl + C para parar.")

    # 🔥 NOVO: Bloco para sair sem erro vermelho no terminal
    try:
        app.run_polling()
    except KeyboardInterrupt:
        print("\n🛑 Bot desligado pelo usuário. Até logo!")
    except Exception as e:
        print(f"\n❌ Erro fatal: {e}")