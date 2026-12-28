import asyncio
import html
import re
from datetime import date, timedelta
from urllib.parse import quote, urlencode

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TelegramError

from config.settings import AREAS, ESTADOS
from src.banco import hoje
from src.logger import registrar_log
from src.valores import formatar_reais

TENTATIVAS = 3
ESPERA = 5  # segundos


class UsuarioBloqueou(Exception):
    """A pessoa bloqueou o bot ou apagou a conta."""


def limpo(valor, limite, padrao="Ver edital"):
    """Corta e escapa: '<' ou '&' soltos fazem o Telegram recusar a mensagem inteira."""
    valor = str(valor or padrao)
    if len(valor) > limite:
        valor = valor[:limite - 1].rstrip() + "…"
    return html.escape(valor)


def quanto_falta(fim):
    dias = (fim - hoje()).days
    return "último dia!" if dias == 0 else "falta 1 dia" if dias == 1 else f"faltam {dias} dias"


def onde(vaga, limite=27):
    """'RJ/MG', ou 'Nacional' quando a vaga não diz os estados. Os que passam do limite viram '+4'."""
    ufs = [uf for uf in vaga.estados if uf != "BR"]
    if not ufs:
        return ESTADOS["BR"]
    return "/".join(ufs[:limite]) + (f" +{len(ufs) - limite}" if len(ufs) > limite else "")


def _dia(valor, padrao="Ver edital"):
    if not valor:
        return padrao
    return (valor if isinstance(valor, date) else date.fromisoformat(valor)).strftime("%d/%m/%Y")


# --- CARTÃO DA VAGA ---
NOVIDADE, ABERTA = "🎯 NOVA OPORTUNIDADE!", "📋 VAGA ABERTA"


def cabecalho_do_lembrete(vaga):
    return f"⏰ LEMBRETE: {quanto_falta(vaga.fim).upper()} PARA A INSCRIÇÃO FECHAR"


def montar_mensagem(vaga, cabecalho=NOVIDADE):
    """Os limites por campo mantêm o total abaixo dos 4096 caracteres do Telegram."""
    dados = vaga.dados
    linhas = [
        f"<b>{cabecalho}</b>",
        "",
        f"<b>📚 {limpo(vaga.titulo, 300)}</b>",
        f"📍 <b>Local:</b> {onde(vaga)}",
    ]
    if vaga.vagas:
        linhas.append(f"👥 <b>Vagas:</b> {vaga.vagas:,}".replace(",", "."))
    linhas += [
        f"💼 <b>Cargo:</b> {limpo(dados.get('cargo_principal') or vaga.cargo, 200)}",
    ]
    if vaga.nivel:
        linhas.append(f"🎓 <b>Nível:</b> {limpo(vaga.nivel, 100)}")
    if vaga.areas:
        areas = ", ".join(AREAS.get(a, a) for a in vaga.areas) + (" e outras" if vaga.outras_areas else "")
        linhas.append(f"🏷️ <b>Áreas:</b> {limpo(areas, 300)}")
    linhas.append(f"💰 <b>Salário:</b> {'até ' + formatar_reais(vaga.salario_maximo) if vaga.salario_maximo else 'Não identificado'}")
    prazo = f"🔴 <b>Inscrições até:</b> {_dia(vaga.fim)}" + (f" ({quanto_falta(vaga.fim)})" if vaga.fim else "")
    if dados:
        linhas += [
            f"🏛️ <b>Banca:</b> {limpo(dados.get('banca_organizadora'), 150)}",
            "",
            f"🟢 <b>Início:</b> {_dia(dados.get('inicio_inscricao'))}",
            prazo,
            f"📝 <b>Prova:</b> {_dia(dados.get('data_prova'), 'A definir')}",
        ]
    else:  # achada pela busca ou por um link, antes de a IA ler
        linhas += ["", prazo, "", "ℹ️ Ainda não li esta vaga por completo. Veja os detalhes na notícia."]
    if dados.get("beneficios"):
        linhas += ["", f"🎁 <b>Benefícios:</b> <i>{limpo(dados['beneficios'], 800)}</i>"]
    if dados.get("resumo"):
        linhas += ["", f"🧠 {limpo(dados['resumo'], 1000)}"]
    return "\n".join(linhas)


def _botao_salvar(vaga_id, salva):
    """O botão diz o que fazer em vez de alternar: dois toques rápidos não se anulam."""
    if salva:
        return InlineKeyboardButton("✅ Salva (toque para tirar)", callback_data=f"fav:{vaga_id}:0")
    return InlineKeyboardButton("⭐ Salvar e me lembrar", callback_data=f"fav:{vaga_id}:1")


def _botao_inscricao(vaga, com_banca):
    """O site da banca ou, quando a notícia não traz o endereço, uma busca pronta por ele."""
    if com_banca and vaga.dados.get("link_inscricao"):
        return InlineKeyboardButton("📝 Site da banca", url=vaga.dados["link_inscricao"])
    busca = f"inscrição concurso {vaga.orgao[:80]} {(vaga.dados.get('banca_organizadora') or '')[:60]}".strip()
    return InlineKeyboardButton("🔎 Procurar inscrição", url=f"https://www.google.com/search?{urlencode({'q': busca})}")


def _botao_compartilhar(vaga, nome_do_bot):
    """Abre a escolha de conversa do Telegram. O link traz o amigo ao bot, já nesta vaga."""
    partes = [vaga.orgao[:80]]
    if vaga.salario_maximo:
        partes.append(f"até {formatar_reais(vaga.salario_maximo).removesuffix(',00')}")
    partes.append(onde(vaga, limite=3))
    if vaga.fim:
        partes.append(f"inscrições até {_dia(vaga.fim)}")
    dados = {"url": f"https://t.me/{nome_do_bot}?start=v{vaga.id}", "text": "📚 " + " · ".join(partes)}
    return InlineKeyboardButton("📤 Compartilhar", url=f"https://t.me/share/url?{urlencode(dados, quote_via=quote)}")


def _botao_interesse(vaga, voltar):
    destino = f"{vaga.id}:{voltar}" if voltar else vaga.id
    if vaga.descartada:
        return InlineKeyboardButton("↩️ Voltar a mostrar", callback_data=f"des:{destino}")
    return InlineKeyboardButton("👎 Não me interessa", callback_data=f"nao:{destino}")


def montar_botoes(vaga, nome_do_bot, voltar=None, com_banca=True):
    links = [_botao_inscricao(vaga, com_banca), InlineKeyboardButton("🔗 Ler a notícia", url=vaga.url)]
    linhas = [links, [_botao_salvar(vaga.id, vaga.salva)],
              [_botao_compartilhar(vaga, nome_do_bot), _botao_interesse(vaga, voltar)]]
    if voltar:
        linhas.append([InlineKeyboardButton("⬅️ Voltar para a lista", callback_data=voltar)])
    return InlineKeyboardMarkup(linhas)


def trocar_botao_salvar(teclado, vaga_id, salva):
    """O mesmo teclado, só com o botão de salvar atualizado."""
    return InlineKeyboardMarkup([
        [_botao_salvar(vaga_id, salva) if (b.callback_data or "").startswith(f"fav:{vaga_id}:") else b for b in linha]
        for linha in teclado.inline_keyboard])


# --- ENVIO ---
def segundos_de_espera(erro, limite=60):
    """Quanto o Telegram pediu para esperar."""
    pedido = erro.retry_after
    return min(pedido.total_seconds() if isinstance(pedido, timedelta) else pedido, limite)


async def enviar(bot, chat_id, texto, teclado, alternativa=None):
    """
    Envia uma mensagem. Devolve True só se o Telegram confirmou o recebimento e levanta
    UsuarioBloqueou se a pessoa não quer mais receber. alternativa: (texto puro, teclado)
    para quando o Telegram recusa a formatação ou um link.
    """
    envio = {"text": texto, "reply_markup": teclado, "parse_mode": "HTML"}
    for tentativa in range(1, TENTATIVAS + 1):
        espera = ESPERA
        try:
            await bot.send_message(chat_id=chat_id, disable_web_page_preview=True, **envio)
            return True
        except Forbidden as e:
            raise UsuarioBloqueou(str(e)) from e
        except BadRequest as e:
            registrar_log(f"Telegram recusou o formato: {e}", "AVISO")
            if alternativa is None:
                break
            envio, alternativa, espera = {"text": alternativa[0], "reply_markup": alternativa[1]}, None, 0
        except RetryAfter as e:
            espera = segundos_de_espera(e)
            registrar_log(f"Telegram pediu para esperar {espera}s", "AVISO")
        except NetworkError as e:
            registrar_log(f"Erro de conexão com o Telegram ({tentativa}/{TENTATIVAS}): {e}", "AVISO")
        except TelegramError as e:  # token inválido: repetir não resolve
            registrar_log(f"Telegram recusou o envio: {e}", "ERRO")
            break
        if tentativa < TENTATIVAS:
            await asyncio.sleep(espera)
    return False


async def enviar_alerta(bot, chat_id, vaga, cabecalho=NOVIDADE):
    """Envia o cartão de uma vaga. Se a formatação for recusada, vai em texto puro."""
    texto = montar_mensagem(vaga, cabecalho)
    puro = f"{html.unescape(re.sub(r'<[^>]+>', '', texto))}\n{vaga.url}"
    enviada = await enviar(bot, chat_id, texto, montar_botoes(vaga, bot.username),
                           (puro, montar_botoes(vaga, bot.username, com_banca=False)))
    if not enviada:
        registrar_log(f"Alerta não entregue: {vaga.titulo[:60]}", "ERRO")
    return enviada
