import logging
import os
import asyncio 
import html
import json
import traceback
from datetime import datetime
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler
from keep_alive import keep_alive  # Importa o truque para manter vivo

# Importações dos seus módulos
from src.scraper import buscar_vagas, extrair_texto_da_pagina 
from src.historico import carregar_historico, salvar_no_historico
from src.logger import registrar_log
from src.inteligencia import analisar_edital_com_ia 
from config.settings import INTERVALO_HORAS, SALARIO_MINIMO

load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
MEU_CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID"))

logging.getLogger("httpx").setLevel(logging.WARNING)

# --- 🧠 MEMÓRIA DINÂMICA ---
CONFIG_GLOBAL = {
    "salario_minimo": SALARIO_MINIMO,
    "pausado": True, 
    "tempo_espera": 40,
    "areas_interesse": [],
    "ultima_verificacao": "Nunca" 
}

# --- 🚨 MANIPULADOR DE ERROS (A GRANDE NOVIDADE) ---
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envia o erro para o log e para o Telegram."""
    
    # 1. Loga no arquivo
    logging.error(msg="Exceção ao lidar com update:", exc_info=context.error)
    registrar_log(f"ERRO CRÍTICO NO BOT: {context.error}", "CRITICO")

    # 2. Formata o erro para enviar no Telegram
    tb_list = traceback.format_exception(None, context.error, context.error.__traceback__)
    tb_string = "".join(tb_list)

    # Corta se for muito grande para não dar erro no Telegram
    message = (
        f"⚠️ <b>ERRO CRÍTICO DETECTADO</b> ⚠️\n\n"
        f"<pre>{html.escape(tb_string[-3500:])}</pre>"
    )

    # 3. Envia para o Admin (se possível)
    if MEU_CHAT_ID:
        try:
            await context.bot.send_message(
                chat_id=MEU_CHAT_ID, 
                text=message, 
                parse_mode=ParseMode.HTML
            )
        except:
            print("Erro ao enviar log para o Telegram.")

# --- COMANDOS ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await update.message.reply_text("🤖 <b>BOT ONLINE (NUVEM ☁️)</b>\nEstou rodando 24/7.\nSe eu falhar, te avisarei aqui.", parse_mode="HTML")

async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    msg = (
        "🤖 <b>COMANDOS</b>\n\n"
        "🎯 <b>Filtros:</b>\n"
        "🔸 <code>/salario 5000</code>\n"
        "🔸 <code>/areas ti, adm</code>\n"
        "🔸 <code>/limpar_areas</code>\n\n"
        "⚙️ <b>Controle:</b>\n"
        "🔹 <code>/buscar</code> (Manual)\n"
        "🔹 <code>/continuar</code> (Auto)\n"
        "🔹 <code>/pausar</code> (Stop)\n"
        "🔹 <code>/config</code> (Status Completo)"
    )
    await update.message.reply_text(msg, parse_mode="HTML")

async def ver_config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    
    areas_txt = ", ".join(CONFIG_GLOBAL['areas_interesse']) if CONFIG_GLOBAL['areas_interesse'] else "Todas"
    status_bot = "🛑 PAUSADO" if CONFIG_GLOBAL['pausado'] else "🟢 AUTO"
    
    msg = (
        f"⚙️ <b>STATUS DO SISTEMA:</b>\n\n"
        f"📡 <b>Estado:</b> {status_bot}\n"
        f"🕒 <b>Última Busca:</b> {CONFIG_GLOBAL['ultima_verificacao']}\n"
        f"💰 <b>Filtro R$:</b> {CONFIG_GLOBAL['salario_minimo']:.2f}\n"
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
    await update.message.reply_text(f"✅ Áreas definidas: {', '.join(lista_areas)}", parse_mode="HTML")

async def limpar_areas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    CONFIG_GLOBAL['areas_interesse'] = []
    await update.message.reply_text("🔄 Filtro removido. Buscando TUDO.", parse_mode="HTML")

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
    await update.message.reply_text("🛑 Pausado.", parse_mode="HTML")

async def continuar_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    CONFIG_GLOBAL['pausado'] = False
    await update.message.reply_text("🟢 Automático ligado.", parse_mode="HTML")

async def comando_buscar_agora(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await update.message.reply_text("🔎 <b>Buscando...</b>", parse_mode="HTML")
    await core_tarefa_vagas(context) 
    await update.message.reply_text("🏁 <b>Fim da busca!</b>", parse_mode="HTML")

# --- MOTOR PRINCIPAL ---

async def job_verificar_vagas(context: ContextTypes.DEFAULT_TYPE):
    if CONFIG_GLOBAL['pausado']: return 
    await core_tarefa_vagas(context)

async def core_tarefa_vagas(context: ContextTypes.DEFAULT_TYPE):
    print(f"\n--- 🧠 Executando Tarefa ---")
    registrar_log("Executando tarefa.", "SISTEMA")
    
    # Atualiza a hora da última execução
    agora = datetime.now().strftime("%d/%m %H:%M:%S")
    CONFIG_GLOBAL['ultima_verificacao'] = agora
    
    try:
        todas_vagas = buscar_vagas()
        links_ja_enviados = carregar_historico()
        vagas_candidatas = [v for v in todas_vagas if v['link'] not in links_ja_enviados]
        
        if vagas_candidatas:
            vagas_aprovadas = []
            
            # --- LIMITE DE VAGAS ---
            # Para testes: use 1 ou 3. Para Produção na Nuvem: use 10 ou 15.
            LIMITE_DE_VAGAS = 3 
            
            total_analise = min(len(vagas_candidatas), LIMITE_DE_VAGAS)
            print(f"🔥 Novas: {len(vagas_candidatas)}. Analisando as {total_analise} primeiras...")

            for i, vaga in enumerate(vagas_candidatas[:total_analise]):
                print(f"   🤖 ({i+1}/{total_analise}): {vaga['titulo']}...")
                texto_pagina = extrair_texto_da_pagina(vaga['link'])
                
                if texto_pagina:
                    dados_ia = analisar_edital_com_ia(texto_pagina, CONFIG_GLOBAL['areas_interesse'])
                    
                    salario_ia = dados_ia.get("salario_valor", 0)
                    match_area = dados_ia.get("tem_match_area", True)
                    limite_atual = CONFIG_GLOBAL['salario_minimo']
                    
                    if (salario_ia == 0 or salario_ia >= limite_atual) and match_area:
                        vaga['analise'] = dados_ia
                        vagas_aprovadas.append(vaga)
                        print(f"      ✅ Aprovado (R$ {salario_ia})")
                    else:
                        motivo = "Salário" if salario_ia < limite_atual else "Área"
                        print(f"      ❌ Reprovado ({motivo})")
                else:
                    vaga['analise'] = {"resumo": "Erro", "salario_valor": 0}
                    vagas_aprovadas.append(vaga)

                salvar_no_historico(vaga['link'])
                
                tempo = CONFIG_GLOBAL['tempo_espera']
                if i < total_analise - 1:
                    print(f"      ⏳ Esperando {tempo}s...")
                    await asyncio.sleep(tempo) 

            if vagas_aprovadas:
                texto = f"🚨 <b>VAGAS ENCONTRADAS</b> 🚨\n\n"
                for vaga in vagas_aprovadas:
                    analise = vaga['analise']
                    val = f"R$ {analise['salario_valor']}" if analise['salario_valor'] > 0 else "N/A"
                    data_prova = analise.get('data_prova', '?')
                    fim_inscricao = analise.get('fim_inscricao', '?')

                    texto += "〰️〰️〰️〰️〰️\n"
                    texto += f"📌 <b>{vaga['titulo']}</b>\n"
                    texto += f"💰 <b>{val}</b>\n"
                    texto += f"📅 <b>Inscrição até:</b> {fim_inscricao}\n"
                    texto += f"📝 <b>Prova:</b> {data_prova}\n"
                    texto += f"ℹ️ <i>{analise.get('resumo', 'Sem resumo')}</i>\n"
                    texto += f"👉 <a href='{vaga['link']}'>📄 <b>VER EDITAL</b></a>\n"
                
                await context.bot.send_message(chat_id=MEU_CHAT_ID, text=texto, parse_mode="HTML", disable_web_page_preview=True)
            else:
                registrar_log("Vagas filtradas.", "INFO")
        else:
            print("💤 Nada novo.")

    except Exception as e:
        registrar_log(f"Erro Crítico: {e}", "CRÍTICO")
        print(f"ERRO: {e}")
        raise e 

# --- INICIALIZAÇÃO ---
if __name__ == '__main__':
    
    # 1. INICIA O SERVIDOR WEB FALSO (Para o Render não desligar o bot)
    keep_alive()
    
    # 2. INICIA O BOT
    application = ApplicationBuilder().token(TOKEN).build()
    
    application.add_error_handler(error_handler)
    
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('buscar', comando_buscar_agora))
    application.add_handler(CommandHandler('ajuda', ajuda))
    application.add_handler(CommandHandler('help', ajuda))
    application.add_handler(CommandHandler('comandos', ajuda))
    application.add_handler(CommandHandler('salario', definir_salario))
    application.add_handler(CommandHandler('pausar', pausar_bot))
    application.add_handler(CommandHandler('continuar', continuar_bot))
    application.add_handler(CommandHandler('config', ver_config))
    application.add_handler(CommandHandler('areas', definir_areas))
    application.add_handler(CommandHandler('limpar_areas', limpar_areas))
    
    job_queue = application.job_queue
    segundos = INTERVALO_HORAS * 3600
    job_queue.run_repeating(job_verificar_vagas, interval=segundos, first=segundos)
    
    print("🤖 Bot V5.5 (Cloud Ready) Iniciado.")
    application.run_polling()