import logging
import os
import asyncio 
import html
import json
import traceback
import requests
from datetime import datetime
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler
from keep_alive import keep_alive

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
    "pausado": False, 
    # MUDANÇA AQUI: 5 segundos é o "Sweet Spot".
    # Garante +- 12 requisições por minuto (o limite é 15).
    "tempo_espera": 5, 
    "areas_interesse": [],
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

# --- 📨 FUNÇÃO AUXILIAR DE ENVIO ---
async def enviar_pacote_telegram(context, lista_vagas):
    """Monta a mensagem HTML e envia para a lista de admins."""
    if not lista_vagas: return

    texto = f"🚨 <b>LOTE DE VAGAS ({len(lista_vagas)})</b> 🚨\n\n"
    
    for vaga in lista_vagas:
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

    chat_destinos = CONFIG_GLOBAL.get('lista_admins', [MEU_CHAT_ID]) 
    
    for chat_id in chat_destinos:
        try:
            await context.bot.send_message(chat_id=chat_id, text=texto, parse_mode="HTML", disable_web_page_preview=True)
        except Exception as e:
            print(f"Erro ao enviar para {chat_id}: {e}")

# --- 💓 AUTO-PING (ANTI-SONECA) ---
async def auto_ping(context: ContextTypes.DEFAULT_TYPE):
    """O bot acessa o próprio site para garantir que o Render não o desligue."""
    # Tenta pegar a URL do Render via variável de ambiente ou usa a fixa
    url = os.getenv("RENDER_EXTERNAL_URL", "https://bot-concursos-rj.onrender.com")
    try:
        response = requests.get(url, timeout=10)
        print(f"💓 Auto-Ping: Mantendo servidor acordado (Status: {response.status_code})")
    except Exception as e:
        print(f"💓 Auto-Ping falhou (Bot pode dormir se não houver tráfego): {e}")

# --- COMANDOS ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    await update.message.reply_text("🤖 <b>BOT ONLINE (V6.2)</b>\nEstou rodando com proteção de Rate Limit (Google AI).", parse_mode="HTML")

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
    
    areas_txt = ", ".join(CONFIG_GLOBAL['areas_interesse']) if CONFIG_GLOBAL['areas_interesse'] else "Todas"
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
    await update.message.reply_text("🛑 <b>PAUSADO!</b>\nO bot vai parar após a análise atual.", parse_mode="HTML")

async def continuar_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    CONFIG_GLOBAL['pausado'] = False
    await update.message.reply_text("🟢 <b>RETOMADO!</b>\nBuscas automáticas reativadas.", parse_mode="HTML")

async def comando_buscar_agora(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MEU_CHAT_ID: return
    
    await update.message.reply_text("🔎 <b>Iniciando busca manual...</b>", parse_mode="HTML")
    # Cria uma tarefa assíncrona para não travar o bot
    context.application.create_task(core_tarefa_vagas(context))

# --- MOTOR PRINCIPAL ---

async def job_verificar_vagas(context: ContextTypes.DEFAULT_TYPE):
    if CONFIG_GLOBAL['pausado']: return 
    await core_tarefa_vagas(context)

async def core_tarefa_vagas(context: ContextTypes.DEFAULT_TYPE):
    print(f"\n--- 🧠 Executando Tarefa ---")
    registrar_log("Executando tarefa.", "SISTEMA")
    
    agora = datetime.now().strftime("%d/%m %H:%M:%S")
    CONFIG_GLOBAL['ultima_verificacao'] = agora
    
    try:
        todas_vagas = buscar_vagas()
        links_ja_enviados = carregar_historico()
        
        # Filtra apenas o que não está no histórico
        vagas_candidatas = [v for v in todas_vagas if v['link'] not in links_ja_enviados]
        
        if vagas_candidatas:
            buffer_envio = [] 
            TAMANHO_DO_LOTE = 10 
            LIMITE_TOTAL_ANALISE = 50 
            total_analise = min(len(vagas_candidatas), LIMITE_TOTAL_ANALISE)
            
            print(f"🔥 Novas: {len(vagas_candidatas)}. Analisando {total_analise}...")

            for i, vaga in enumerate(vagas_candidatas[:total_analise]):
                
                # TRAVA DE SEGURANÇA (PAUSA IMEDIATA)
                if CONFIG_GLOBAL['pausado']:
                    print("✋ Parando ciclo (Pausado pelo usuário).")
                    break

                print(f"   🤖 ({i+1}/{total_analise}): {vaga['titulo']}...")
                texto_pagina = extrair_texto_da_pagina(vaga['link'])
                
                if texto_pagina:
                    # >>> AQUI OCORRE A CHAMADA PARA A IA <<<
                    dados_ia = analisar_edital_com_ia(texto_pagina, CONFIG_GLOBAL['areas_interesse'])
                    
                    salario_ia = dados_ia.get("salario_valor", 0)
                    match_area = dados_ia.get("tem_match_area", True)
                    limite_atual = CONFIG_GLOBAL['salario_minimo']
                    
                    if (salario_ia == 0 or salario_ia >= limite_atual) and match_area:
                        vaga['analise'] = dados_ia
                        buffer_envio.append(vaga)
                        print(f"      ✅ Aprovado (Buffer: {len(buffer_envio)})")
                    else:
                        motivo = "Salário" if salario_ia < limite_atual else "Área"
                        print(f"      ❌ Reprovado ({motivo})")
                else:
                    vaga['analise'] = {"resumo": "Erro leitura", "salario_valor": 0}
                    buffer_envio.append(vaga)

                # Salva no histórico para não analisar de novo
                salvar_no_historico(vaga['link'])
                
                # Envio em lotes (para não floodar o Telegram)
                if len(buffer_envio) >= TAMANHO_DO_LOTE:
                    print(f"📦 Enviando lote de {TAMANHO_DO_LOTE} vagas...")
                    await enviar_pacote_telegram(context, buffer_envio)
                    buffer_envio = [] 
                
                # --- O FREIO ANTI-BLOQUEIO DO GOOGLE ---
                tempo = CONFIG_GLOBAL['tempo_espera'] # Agora é 5 segundos
                if i < total_analise - 1:
                    print(f"      ⏳ Esperando {tempo}s (Rate Limit)...")
                    # Usamos asyncio.sleep ao invés de time.sleep
                    # Isso permite que o bot continue lendo comandos do Telegram enquanto espera
                    await asyncio.sleep(tempo)
                    
            # Envia o resto que sobrou no buffer
            if buffer_envio:
                print(f"📦 Enviando sobras ({len(buffer_envio)} vagas)...")
                await enviar_pacote_telegram(context, buffer_envio)

            if not buffer_envio and total_analise > 0:
                 print("🏁 Finalizado sem envios pendentes.")

        else:
            print("💤 Nada novo.")

    except Exception as e:
        registrar_log(f"Erro Crítico: {e}", "CRÍTICO")
        print(f"ERRO: {e}")
        # Não damos raise aqui para não derrubar o bot todo, apenas logamos
        pass

# --- INICIALIZAÇÃO ---
if __name__ == '__main__':
    keep_alive()
    
    application = ApplicationBuilder().token(TOKEN).build()
    
    application.add_error_handler(error_handler)
    
    # Comandos
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('buscar', comando_buscar_agora))
    application.add_handler(CommandHandler('ajuda', ajuda))
    application.add_handler(CommandHandler('help', ajuda))
    application.add_handler(CommandHandler('salario', definir_salario))
    application.add_handler(CommandHandler('pausar', pausar_bot))
    application.add_handler(CommandHandler('continuar', continuar_bot))
    application.add_handler(CommandHandler('config', ver_config))
    application.add_handler(CommandHandler('areas', definir_areas))
    application.add_handler(CommandHandler('limpar_areas', limpar_areas))
    
    job_queue = application.job_queue
    
    # Tarefa de Vagas (Busca principal)
    segundos = INTERVALO_HORAS * 3600
    job_queue.run_repeating(job_verificar_vagas, interval=segundos, first=segundos)
    
    # Tarefa de Auto-Ping (A cada 10 min)
    job_queue.run_repeating(auto_ping, interval=600, first=10)
    
    print("🤖 Bot V6.2 Iniciado (Rate Limit: 5s).")
    
    try:
        application.run_polling()
    except KeyboardInterrupt:
        print("\n🛑 Bot desligado manualmente.")
    except Exception as e:
        print(f"\n❌ Erro fatal: {e}")