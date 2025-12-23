import logging
import os
import asyncio 
import html
import traceback
import requests
from datetime import datetime
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler
from keep_alive import keep_alive

# --- IMPORTAÇÕES DA NOVA ARQUITETURA ---
from src.scraper import buscar_vagas, extrair_texto_da_pagina 
from src.historico import carregar_historico, salvar_no_historico, inicializar_banco
from src.logger import registrar_log
from src.inteligencia import analisar_edital_com_ia 
from src.notificador import enviar_telegram_formatado # <--- O novo notificador rico
from config.settings import INTERVALO_HORAS, SALARIO_MINIMO

load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
# Tenta pegar CHAT_ID ou TELEGRAM_CHAT_ID (compatibilidade)
MEU_CHAT_ID = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID")
if MEU_CHAT_ID:
    MEU_CHAT_ID = int(MEU_CHAT_ID)

logging.getLogger("httpx").setLevel(logging.WARNING)

# --- 🧠 MEMÓRIA DINÂMICA (Seus comandos controlam isso) ---
CONFIG_GLOBAL = {
    "salario_minimo": SALARIO_MINIMO,
    "pausado": False, 
    "tempo_espera": 10, # Aumentei um pouco para garantir segurança da IA
    "areas_interesse": [], # Se vazio [], busca tudo.
    "ultima_verificacao": "Nunca",
    "lista_admins": [MEU_CHAT_ID] 
}

# --- 🚨 MANIPULADOR DE ERROS ---
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envia o erro para o log e para o Telegram."""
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

# --- 💓 AUTO-PING (ANTI-SONECA) ---
async def auto_ping(context: ContextTypes.DEFAULT_TYPE):
    """O bot acessa o próprio site para garantir que o Render não o desligue."""
    url = os.getenv("RENDER_EXTERNAL_URL") # Pega a URL do Render automaticamente
    hora = datetime.now().strftime("%H:%M:%S")
    if not url: return

    try:
        requests.get(url, timeout=10)
        # print(f"[{hora}] 💓 Auto-Ping OK")
    except Exception as e:
        print(f"[{hora}] ⚠️ Auto-Ping falhou: {e}")

# --- COMANDOS DE CONTROLE (Mantidos 100%) ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await update.message.reply_text("🤖 <b>BOT ONLINE (V7.0 - AI Powered)</b>\nEstou rodando com análise de editais e envio rico.", parse_mode="HTML")

async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    msg = (
        "🤖 <b>COMANDOS</b>\n\n"
        "🎯 <b>Filtros:</b>\n"
        "🔸 <code>/salario 5000</code>\n"
        "🔸 <code>/areas ti, adm</code>\n"
        "🔸 <code>/limpar_areas</code>\n\n"
        "⚙️ <b>Controle:</b>\n"
        "🔹 <code>/buscar</code> (Forçar busca agora)\n"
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

# --- MOTOR PRINCIPAL ATUALIZADO (Integração Scraper + IA + Notificador) ---

async def job_verificar_vagas(context: ContextTypes.DEFAULT_TYPE):
    if CONFIG_GLOBAL['pausado']: return 
    await core_tarefa_vagas(context)

async def core_tarefa_vagas(context: ContextTypes.DEFAULT_TYPE):
    hora_atual = datetime.now().strftime("%H:%M:%S")
    print(f"\n[{hora_atual}] 🔎 INICIANDO VARREDURA...")
    registrar_log("Executando tarefa.", "SISTEMA")
    
    CONFIG_GLOBAL['ultima_verificacao'] = datetime.now().strftime("%d/%m %H:%M:%S")
    
    try:
        # 1. Scraper (Coleta Links)
        todas_vagas = buscar_vagas()
        
        # 2. Filtro de Banco de Dados (Ignora Repetidos)
        links_ja_enviados = carregar_historico()
        vagas_candidatas = [v for v in todas_vagas if v['link'] not in links_ja_enviados]
        
        if not vagas_candidatas:
            print(f"[{hora_atual}] 💤 Nada novo no front.")
            return

        print(f"[{hora_atual}] 🔥 {len(vagas_candidatas)} Novas oportunidades. Iniciando análise IA...")

        # Limite de segurança para não estourar a API num dia de loucura
        LIMITE_ANALISE = 20 
        
        for i, vaga in enumerate(vagas_candidatas[:LIMITE_ANALISE]):
            
            if CONFIG_GLOBAL['pausado']:
                print("🛑 Pausa solicitada pelo usuário.")
                break

            titulo = vaga['titulo']
            link = vaga['link']
            
            print(f"   🤖 Analisando ({i+1}): {titulo[:30]}...")

            # 3. Extração de Texto
            texto_pagina = extrair_texto_da_pagina(link)
            
            if texto_pagina:
                # 4. Inteligência Artificial
                dados_ia = analisar_edital_com_ia(texto_pagina, CONFIG_GLOBAL['areas_interesse'])
                
                salario_ia = dados_ia.get("salario_valor", 0)
                match_area = dados_ia.get("tem_match_area", True)
                limite_minimo = CONFIG_GLOBAL['salario_minimo']
                
                # Regra de Aprovação
                # Se salario for 0 (não achou), ele passa se tiver match de área.
                # Se salario for > 0, tem que ser maior que o minimo.
                aprovado_salario = (salario_ia == 0) or (salario_ia >= limite_minimo)
                
                if match_area and aprovado_salario:
                    print(f"      ✅ VAGA APROVADA! Enviando...")
                    
                    # 5. Envio Rico (Notificador Novo)
                    # Nota: enviar_telegram_formatado usa 'requests' (síncrono), mas tudo bem aqui
                    enviar_telegram_formatado(titulo, link, dados_ia)
                    
                    # Salva no banco APENAS se enviou
                    salvar_no_historico(link)
                else:
                    motivo = "Área Incompatível" if not match_area else "Salário Baixo"
                    print(f"      ❌ Rejeitado pela IA: {motivo}")
                    # Opcional: Salvar no histórico para não analisar de novo?
                    # Eu recomendo salvar para economizar API:
                    salvar_no_historico(link)

            else:
                print("      ⚠️ Erro ao ler página. Pulando.")
            
            # Rate Limit (Delay) para não ser bloqueado
            tempo = CONFIG_GLOBAL['tempo_espera']
            if i < len(vagas_candidatas) - 1:
                await asyncio.sleep(tempo)

        print(f"[{hora_atual}] 🏁 Ciclo finalizado.")

    except Exception as e:
        registrar_log(f"Erro Crítico Core: {e}", "CRÍTICO")
        print(f"❌ ERRO: {e}")

# --- INICIALIZAÇÃO ---
if __name__ == '__main__':
    keep_alive() # Mantém servidor web ativo
    inicializar_banco() # Garante tabelas no Neon
    
    application = ApplicationBuilder().token(TOKEN).build()
    application.add_error_handler(error_handler)
    
    # Registro de Comandos
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('buscar', comando_buscar_agora))
    application.add_handler(CommandHandler('ajuda', ajuda))
    application.add_handler(CommandHandler('salario', definir_salario))
    application.add_handler(CommandHandler('pausar', pausar_bot))
    application.add_handler(CommandHandler('continuar', continuar_bot))
    application.add_handler(CommandHandler('config', ver_config))
    application.add_handler(CommandHandler('areas', definir_areas))
    application.add_handler(CommandHandler('limpar_areas', limpar_areas))
    
    # Agendamento
    job_queue = application.job_queue
    segundos = INTERVALO_HORAS * 3600
    # Executa a primeira busca após 30 segundos de ligar
    job_queue.run_repeating(job_verificar_vagas, interval=segundos, first=30)
    job_queue.run_repeating(auto_ping, interval=600, first=60)
    
    print("🤖 Bot V7.0 Iniciado e Pronto!")
    
    application.run_polling()