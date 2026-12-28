import asyncio
import logging
import os
import re
import sys
from weakref import WeakValueDictionary

import httpx
import requests
from dotenv import load_dotenv
from telegram import BotCommand, ForceReply, Update
from telegram.error import BadRequest, RetryAfter, TelegramError
from telegram.ext import (ApplicationBuilder, BaseUpdateProcessor, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)
from telegram.request import HTTPXRequest

from config.settings import AREAS, ESCOLARIDADES, ESTADOS, INTERVALO_ANALISE
from keep_alive import keep_alive
from src import menu, oportunidades, sessao, usuarios, varredura
from src.banco import inicializar_banco
from src.logger import registrar_log
from src.notificador import ABERTA, montar_botoes, montar_mensagem, segundos_de_espera, trocar_botao_salvar
from src.valores import interpretar_valor

load_dotenv()

TOKEN = (os.getenv("TELEGRAM_TOKEN") or "").strip()
ADMIN_CHAT_ID = int(os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID") or 0)

PERGUNTA_SALARIO = "Qual o valor?"
SALARIO_MAXIMO = 1_000_000

logging.getLogger("httpx").setLevel(logging.WARNING)

COMANDOS = {
    "vagas": "Ver vagas abertas", "buscar": "Procurar por órgão, cargo ou cidade", "salvas": "Vagas que você salvou",
    "filtros": "Ver e mudar seus filtros", "alertas": "Na hora, uma vez por dia ou pausados",
    "estados": "Escolher estados", "areas": "Escolher áreas", "escolaridade": "Escolher escolaridade",
    "salario": "Definir salário mínimo", "ajuda": "Como funciona",
    "privacidade": "O que eu guardo sobre você", "excluir_conta": "Apagar seus dados",
}


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    registrar_log(f"ERRO: {type(context.error).__name__}: {context.error}", "CRÍTICO")
    if isinstance(update, Update) and update.effective_chat:
        await responder(update, "❌ Algo deu errado aqui. Tente de novo em instantes.")


class UmaPorConversa(BaseUpdateProcessor):
    """Atende várias pessoas ao mesmo tempo, mas os toques de cada uma na ordem em que ela tocou."""

    def __init__(self):
        super().__init__(256)
        self._conversas = WeakValueDictionary()

    async def do_process_update(self, update, coroutine):
        chat = getattr(getattr(update, "effective_chat", None), "id", None)
        async with self._conversas.setdefault(chat, asyncio.Lock()):
            await coroutine

    async def initialize(self): pass
    async def shutdown(self): pass


# --- TELAS ---
async def responder(update: Update, texto, teclado=None):
    """Manda uma mensagem nova."""
    await update.effective_chat.send_message(texto, reply_markup=teclado, parse_mode="HTML", disable_web_page_preview=True)


async def _editar(chamada, *args, repetir=True, **kwargs):
    try:
        await chamada(*args, **kwargs)
    except RetryAfter as e:  # toques rápidos demais para o Telegram
        if not repetir:
            raise
        await asyncio.sleep(segundos_de_espera(e, limite=10))
        await _editar(chamada, *args, repetir=False, **kwargs)
    except BadRequest as e:
        if "not modified" not in str(e).lower():  # dois toques no mesmo botão: a tela já está certa
            raise


async def mostrar(update: Update, texto, teclado=None):
    """Num toque, a própria mensagem vira a próxima tela. Num comando, manda uma nova."""
    clique = update.callback_query
    if clique and clique.message and clique.message.is_accessible:
        await _editar(clique.edit_message_text, texto, reply_markup=teclado, parse_mode="HTML", disable_web_page_preview=True)
    else:
        await responder(update, texto, teclado)


async def redesenhar(clique, teclado):
    """Muda só os botões, sem mexer no texto."""
    if clique.message and clique.message.is_accessible:
        await _editar(clique.edit_message_reply_markup, teclado)


async def atender(clique, aviso=None, alerta=False):
    """Tira o reloginho do botão e, se houver aviso, mostra por cima da tela."""
    try:
        await clique.answer(aviso, show_alert=alerta)
    except BadRequest as e:  # toque antigo, feito enquanto o bot estava desligado
        registrar_log(f"Toque não confirmado: {e}", "AVISO")


# --- APOIO ---
async def usuario_atual(update: Update):
    """Quem está falando. Cada pessoa só enxerga e muda os próprios dados, pelo chat dela."""
    usuario = await sessao.obter(update.effective_chat.id)
    if usuario is None:
        await responder(update, "Mande /start para começar.")
    return usuario


def gravar_em_seguida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Leva a escolha ao banco sem fazer a pessoa esperar. Ao desligar, o bot termina isto antes."""
    context.application.create_task(sessao.gravar(update.effective_chat.id), update=update)


def coletar_logo(context: ContextTypes.DEFAULT_TYPE):
    context.job_queue.run_once(job_coletar, when=1)


async def mostrar_etapa(update: Update, context: ContextTypes.DEFAULT_TYPE, etapa, usuario):
    context.chat_data["espera_salario"] = etapa == "sal"  # nessa tela, um número digitado é o salário
    await mostrar(update, *menu.tela(etapa, usuario))


async def concluir_cadastro(update: Update, context: ContextTypes.DEFAULT_TYPE, usuario):
    """Última etapa: libera o painel e já manda ler os estados escolhidos."""
    if not usuario.estados:
        await mostrar_etapa(update, context, "uf", usuario)
        return
    await sessao.gravar(usuario.chat_id)
    usuario = sessao.guardar(await asyncio.to_thread(usuarios.concluir_configuracao, usuario.chat_id))
    await responder(update, menu.texto_configurado(usuario), menu.teclado_principal())
    if update.callback_query:
        try:
            await update.callback_query.delete_message()  # as perguntas já cumpriram o papel
        except (TelegramError, TypeError) as e:
            registrar_log(f"Mensagem do cadastro não removida: {e}", "AVISO")
    coletar_logo(context)
    context.job_queue.run_once(job_boas_vindas, when=2)  # se outra pessoa já acompanha o estado, há vagas prontas


# --- COMANDOS E BOTÕES DO TECLADO ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await sessao.gravar(chat_id)
    usuario = sessao.guardar(await asyncio.to_thread(
        usuarios.registrar, update.effective_user.id, chat_id, chat_id == ADMIN_CHAT_ID))
    compartilhada = re.fullmatch(r"v(\d{1,9})", context.args[0]) if context.args else None
    if compartilhada:  # chegou pelo link que um amigo mandou: vê a vaga antes de qualquer pergunta
        await abrir_vaga(update, usuario, int(compartilhada[1]))
    if not usuario.configurado:
        await mostrar_etapa(update, context, "uf", usuario)
    elif not compartilhada:
        await responder(update, menu.texto_filtros(usuario), menu.teclado_principal())


async def tela_da_lista(usuario, destino):
    """A tela de um destino: 'li:5', 'sv:0' ou 'bu:0:prefeitura niteroi' (veja menu.destino)."""
    origem, inicio, *termo = destino.split(":")
    if origem == "sv":
        return menu.tela_salvas(await asyncio.to_thread(oportunidades.listar_salvas, usuario.id, int(inicio)))
    if origem == "bu":
        return menu.tela_busca(await asyncio.to_thread(oportunidades.buscar, usuario.id, termo[0], int(inicio)), termo[0])
    return menu.tela_lista(await asyncio.to_thread(oportunidades.listar, usuario.id, int(inicio)))


async def mostrar_lista(update: Update, usuario, destino="li:0"):
    await mostrar(update, *await tela_da_lista(usuario, destino))


async def ver_vagas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    usuario = await usuario_atual(update)
    if usuario and usuario.configurado:
        await mostrar_lista(update, usuario)
    elif usuario:  # parou no meio do cadastro: continua de onde faz sentido
        await mostrar_etapa(update, context, "ar" if usuario.estados else "uf", usuario)


async def ver_salvas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if usuario := await usuario_atual(update):
        await mostrar_lista(update, usuario, "sv:0")


async def buscar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/buscar sozinho explica; com texto, já procura."""
    context.chat_data["espera_salario"] = False
    if context.args:
        await procurar(update, " ".join(context.args))
    else:
        await responder(update, menu.TEXTO_BUSCA)


async def procurar(update: Update, texto):
    if usuario := await usuario_atual(update):
        if termo := oportunidades.termo_de_busca(texto):
            await mostrar_lista(update, usuario, menu.destino("bu", 0, termo))
        else:
            await responder(update, menu.TEXTO_BUSCA)


async def ver_alertas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if usuario := await usuario_atual(update):
        await mostrar(update, *menu.tela_alertas(usuario))


async def ver_filtros(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if usuario := await usuario_atual(update):
        if usuario.configurado:
            await mostrar(update, *menu.tela_filtros(usuario))
        else:
            await mostrar_etapa(update, context, "uf", usuario)


def escolher(etapa):
    async def abrir_etapa(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if usuario := await usuario_atual(update):
            await mostrar_etapa(update, context, etapa, usuario)
    return abrir_etapa


async def escolher_salario(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await escolher("sal")(update, context)
    elif await usuario_atual(update):
        await gravar_salario(update, context, " ".join(context.args))


async def gravar_salario(update: Update, context: ContextTypes.DEFAULT_TYPE, texto):
    valor = interpretar_valor(texto)
    if valor is None or valor > SALARIO_MAXIMO:
        await responder(update, "❌ Não entendi o valor. Exemplo: 5000")
        return
    context.chat_data["espera_salario"] = False
    usuario = sessao.trocar(update.effective_chat.id, salario_minimo=valor)
    if usuario.configurado:
        gravar_em_seguida(update, context)
        await mostrar(update, *menu.tela_filtros(usuario))
    else:
        await concluir_cadastro(update, context, usuario)


async def pausar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if usuario := await usuario_atual(update):
        usuario = sessao.trocar(usuario.chat_id, recebe_alertas=not usuario.recebe_alertas)
        gravar_em_seguida(update, context)
        await mostrar(update, *menu.tela_filtros(usuario))


async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await responder(update, menu.TEXTO_AJUDA)


async def privacidade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await responder(update, menu.TEXTO_PRIVACIDADE)


async def excluir_conta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await usuario_atual(update):
        await responder(update, "🗑️ <b>Apagar seus dados?</b>\n\nVou apagar suas escolhas, as vagas salvas e descartadas "
                                "e o histórico de vagas recebidas. Isso não pode ser desfeito.", menu.teclado_exclusao())


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != ADMIN_CHAT_ID:
        return
    numeros = await asyncio.to_thread(oportunidades.numeros)
    hoje = await asyncio.to_thread(oportunidades.analises_hoje)
    await responder(update, menu.texto_admin(numeros, varredura.fontes_com_erro, varredura.ia_em_descanso(), hoje))


BOTOES = {
    menu.VER_VAGAS: ver_vagas, menu.SALVAS_BT: ver_salvas, menu.BUSCAR_BT: buscar, menu.FILTROS_BT: ver_filtros,
    menu.AJUDA_BT: ajuda,
    # do teclado antigo, que fica na tela da pessoa até o próximo /start
    menu.ESTADOS_BT: escolher("uf"), menu.AREAS_BT: escolher("ar"), menu.SALARIO_BT: escolher("sal"),
    menu.ALERTAS_ANTIGO: pausar, menu.PERFIL_ANTIGO: ver_filtros,
}


async def processar_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip()
    respondida = update.message.reply_to_message
    if texto in BOTOES:
        await BOTOES[texto](update, context)
    elif context.chat_data.get("espera_salario") or (respondida and PERGUNTA_SALARIO in (respondida.text or "")):
        if await usuario_atual(update):
            await gravar_salario(update, context, texto)
    else:  # qualquer outro texto é uma busca
        await procurar(update, texto)


# --- BOTÕES DENTRO DAS MENSAGENS ---
DESTINO = r"(?:li|sv):\d{1,6}|bu:\d{1,6}:[a-z0-9 ]{1,40}"
MARCAVEIS = {"uf": ("estados", ESTADOS), "ar": ("areas", AREAS), "es": ("escolaridades", ESCOLARIDADES)}


async def processar_clique(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clique = update.callback_query
    tipo, _, valor = clique.data.partition(":")
    usuario = await sessao.obter(update.effective_chat.id)
    if usuario is None:
        await atender(clique, "Mande /start para começar.")
    elif tipo == "uf" and valor == "ok" and not usuario.estados:
        await atender(clique, "Escolha pelo menos um estado.", alerta=True)
    elif tipo in MARCAVEIS and valor != "ok":
        await marcar(update, context, usuario, tipo, valor)
    elif tipo == "fav" and (partes := re.fullmatch(r"(\d{1,9}):([01])", valor)):
        await favoritar(clique, usuario, int(partes[1]), partes[2] == "1")
    elif tipo in ("vg", "nao", "des") and (partes := re.fullmatch(rf"(\d{{1,9}})(?::({DESTINO}))?", valor)):
        await {"vg": abrir_vaga, "nao": descartar, "des": desfazer}[tipo](update, usuario, int(partes[1]), partes[2])
    else:
        await asyncio.gather(atender(clique), navegar(update, context, usuario, tipo, valor))


async def marcar(update: Update, context: ContextTypes.DEFAULT_TYPE, usuario, tipo, valor):
    """Liga ou desliga uma opção: a tela responde na hora e o banco é gravado em seguida."""
    campo, opcoes = MARCAVEIS[tipo]
    atuais = getattr(usuario, campo)
    if valor == "todas" and tipo != "uf":
        novas = ()
    elif valor in opcoes:
        novas = tuple(o for o in atuais if o != valor) if valor in atuais else (*atuais, valor)
    else:
        await atender(update.callback_query)
        return
    usuario = sessao.trocar(usuario.chat_id, **{campo: novas})
    gravar_em_seguida(update, context)
    await asyncio.gather(atender(update.callback_query), redesenhar(update.callback_query, menu.tela(tipo, usuario)[1]))


async def navegar(update: Update, context: ContextTypes.DEFAULT_TYPE, usuario, tipo, valor):
    if tipo in MARCAVEIS and usuario.configurado:  # "Pronto"
        await mostrar(update, *menu.tela_filtros(usuario))
        if tipo == "uf":
            await sessao.gravar(usuario.chat_id)  # a coleta lê do banco os estados novos
            coletar_logo(context)
    elif tipo in MARCAVEIS:  # "Continuar"
        await mostrar_etapa(update, context, menu.ETAPAS[menu.ETAPAS.index(tipo) + 1], usuario)
    elif tipo == "ir" and valor in menu.ETAPAS:
        await mostrar_etapa(update, context, valor, usuario)
    elif tipo == "ir" and valor == "filtros":
        await ver_filtros(update, context)
    elif tipo == "ir" and valor == "alertas":
        await mostrar(update, *menu.tela_alertas(usuario))
    elif re.fullmatch(DESTINO, f"{tipo}:{valor}"):
        await mostrar_lista(update, usuario, f"{tipo}:{valor}")

    elif tipo == "sal" and valor == "outro":
        context.chat_data["espera_salario"] = True
        await responder(update, f"✏️ {PERGUNTA_SALARIO} Exemplo: 4500", ForceReply(selective=True))
    elif tipo == "sal":
        await gravar_salario(update, context, valor)
    elif tipo == "alertas" and valor in ("0", "1", "dia"):
        resumo = usuario.resumo_diario if valor == "0" else valor == "dia"
        usuario = sessao.trocar(usuario.chat_id, recebe_alertas=valor != "0", resumo_diario=resumo)
        gravar_em_seguida(update, context)
        await mostrar(update, *menu.tela_filtros(usuario))

    elif tipo == "excluir" and valor == "sim":
        sessao.esquecer(usuario.chat_id)
        await asyncio.to_thread(usuarios.excluir, usuario.chat_id)
        await mostrar(update, "✅ Seus dados foram apagados. Se quiser voltar, é só mandar /start.")
    elif tipo == "excluir":
        await mostrar(update, "Certo, nada foi apagado.")


async def abrir_vaga(update: Update, usuario, vaga_id, voltar=None):
    """O cartão de uma vaga. Vindo de uma lista, ele toma o lugar dela e tem um botão para voltar ao mesmo ponto."""
    clique, nome_do_bot = update.callback_query, update.get_bot().username
    vaga = await asyncio.to_thread(oportunidades.abrir, usuario.id, vaga_id)
    if vaga is None:
        if clique:
            await atender(clique, menu.VAGA_ENCERRADA, alerta=True)
        await (mostrar_lista(update, usuario, voltar) if voltar else mostrar(update, menu.VAGA_ENCERRADA))
        return
    texto = montar_mensagem(vaga, ABERTA)
    try:
        await asyncio.gather(mostrar(update, texto, montar_botoes(vaga, nome_do_bot, voltar)),
                             *([atender(clique)] if clique else []))
    except BadRequest as e:  # o Telegram recusou o link da banca que a IA encontrou
        registrar_log(f"Cartão sem o link da banca: {e}", "AVISO")
        await mostrar(update, texto, montar_botoes(vaga, nome_do_bot, voltar, com_banca=False))


async def descartar(update: Update, usuario, vaga_id, voltar=None):
    orgao = await asyncio.to_thread(oportunidades.descartar, usuario.id, vaga_id)
    if orgao is None:
        await atender(update.callback_query, menu.VAGA_ENCERRADA, alerta=True)
        return
    if voltar:
        tela = menu.com_desfazer(await tela_da_lista(usuario, voltar), orgao, vaga_id, voltar)
    else:
        tela = menu.tela_descartada(orgao, vaga_id)
    await asyncio.gather(atender(update.callback_query, menu.AVISO_DESCARTADA), mostrar(update, *tela))


async def desfazer(update: Update, usuario, vaga_id, voltar=None):
    await asyncio.to_thread(oportunidades.desfazer_descarte, usuario.id, vaga_id)
    await abrir_vaga(update, usuario, vaga_id, voltar)


async def favoritar(clique, usuario, vaga_id, salvar):
    aviso = "Tirada das salvas."
    if salvar:
        salva = await asyncio.to_thread(oportunidades.salvar_vaga, usuario.id, vaga_id)
        if salva is None:
            await atender(clique, menu.VAGA_ENCERRADA, alerta=True)
            return
        aviso = menu.aviso_salva(salva[0])
    else:
        await asyncio.to_thread(oportunidades.remover_salva, usuario.id, vaga_id)
    teclado = getattr(clique.message, "reply_markup", None)
    await asyncio.gather(atender(clique, aviso),
                         *([redesenhar(clique, trocar_botao_salvar(teclado, vaga_id, salvar))] if teclado else []))


# --- TRABALHO DE FUNDO ---
async def job_coletar(context: ContextTypes.DEFAULT_TYPE):
    await varredura.coletar()


async def job_processar(context: ContextTypes.DEFAULT_TYPE):
    await varredura.processar(context.bot)


async def job_boas_vindas(context: ContextTypes.DEFAULT_TYPE):
    await varredura.dar_boas_vindas(context.bot)


async def job_avisar_do_dia(context: ContextTypes.DEFAULT_TYPE):
    await varredura.avisar_do_dia(context.bot)


async def auto_ping(context: ContextTypes.DEFAULT_TYPE):
    url = os.getenv("RENDER_EXTERNAL_URL")
    if url:
        await asyncio.to_thread(requests.get, url, timeout=10)


# --- START ---
async def publicar_perfil(app):
    """Nome, comandos e textos que a pessoa vê antes do /start. Se falhar, o bot liga assim mesmo."""
    try:
        await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMANDOS.items()])
        if (await app.bot.get_my_name()).name != menu.NOME:
            await app.bot.set_my_name(menu.NOME)
        if (await app.bot.get_my_description()).description != menu.DESCRICAO:
            await app.bot.set_my_description(menu.DESCRICAO)
        if (await app.bot.get_my_short_description()).short_description != menu.FRASE_DO_PERFIL:
            await app.bot.set_my_short_description(menu.FRASE_DO_PERFIL)
    except TelegramError as e:
        registrar_log(f"Perfil do bot não atualizado: {e}", "AVISO")


def montar_aplicacao(construtor):
    app = construtor.post_init(publicar_perfil).concurrent_updates(UmaPorConversa()).build()
    app.add_error_handler(error_handler)

    privado = filters.ChatType.PRIVATE
    for comandos, funcao in (
            (['start', 'menu'], start), ('vagas', ver_vagas), ('buscar', buscar), ('salvas', ver_salvas),
            (['filtros', 'perfil'], ver_filtros), ('alertas', ver_alertas),
            ('estados', escolher("uf")), ('areas', escolher("ar")), ('escolaridade', escolher("es")),
            ('salario', escolher_salario), ('pausar', pausar), ('ajuda', ajuda), ('privacidade', privacidade),
            ('excluir_conta', excluir_conta), ('admin', admin)):
        app.add_handler(CommandHandler(comandos, funcao, privado))
    app.add_handler(CallbackQueryHandler(processar_clique))
    app.add_handler(MessageHandler(privado & filters.TEXT & ~filters.COMMAND, processar_texto))

    app.job_queue.run_repeating(job_coletar, interval=300, first=10)
    app.job_queue.run_repeating(job_processar, interval=INTERVALO_ANALISE, first=30)
    app.job_queue.run_repeating(job_avisar_do_dia, interval=900, first=60)
    app.job_queue.run_repeating(auto_ping, interval=600, first=60)
    return app


def main():
    faltando = [nome for nome in ("TELEGRAM_TOKEN", "GEMINI_API_KEY", "DATABASE_URL") if not os.getenv(nome)]
    if not ADMIN_CHAT_ID:
        faltando.append("CHAT_ID")
    if faltando:
        sys.exit(f"❌ Configure no .env (ou no painel do Render): {', '.join(faltando)}")

    keep_alive()
    inicializar_banco()

    # Silencia avisos chatos
    logging.getLogger("apscheduler").setLevel(logging.ERROR)

    # Conexão mantida aberta por 1 minuto: abrir uma nova a cada toque triplica a demora
    limites = httpx.Limits(max_connections=256, max_keepalive_connections=32, keepalive_expiry=60)
    app = montar_aplicacao(ApplicationBuilder().token(TOKEN).request(
        HTTPXRequest(connection_pool_size=256, httpx_kwargs={"limits": limites})))
    print("🤖 Bot de Concursos V9.0 iniciado!")
    print("👉 Pressione Ctrl + C para parar.")
    # Sempre explícito: sem isso o Telegram repete a lista usada pela última versão do bot,
    # e os toques nos botões podem nunca chegar.
    app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])


if __name__ == '__main__':
    main()
