from datetime import timezone
from html import escape
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup

from config.settings import (ANALISES_POR_DIA, AREAS, DIAS_LEMBRETE, ESCOLARIDADES, ESTADOS, HORARIO_AVISOS,
                             SALARIOS_SUGERIDOS, VAGAS_NO_RESUMO, VAGAS_POR_PAGINA)
from src.banco import hoje
from src.notificador import limpo, onde, quanto_falta
from src.valores import formatar_reais

# Teclado fixo
VER_VAGAS, SALVAS_BT = "🔎 Ver vagas abertas", "⭐ Salvas"
BUSCAR_BT, FILTROS_BT, AJUDA_BT = "🔍 Buscar", "⚙️ Meus filtros", "❓ Ajuda"
# Botões dos filtros. Estados, áreas e salário também estavam no teclado antigo, que pode estar na tela de alguém
ESTADOS_BT, AREAS_BT, ESCOLARIDADE_BT, SALARIO_BT = "📍 Estados", "🎯 Áreas", "🎓 Escolaridade", "💰 Salário"
ALERTAS_BT = "🔔 Alertas"
ALERTAS_ANTIGO, PERFIL_ANTIGO = "⏯️ Pausar/Retomar", "⚙️ Meu perfil"

NOME = "Vem Concurso"  # até 64 caracteres
# Tela vazia, antes do /start (até 512 caracteres), e frase do perfil e do link compartilhado (até 120)
DESCRICAO = (
    "🎯 Receba só os concursos públicos que combinam com você.\n\n"
    "Escolha estados, áreas e salário mínimo. Eu leio as publicações todos os dias e aviso aqui, "
    "com prazo, salário e resumo. Só inscrições abertas. Grátis.\n\n"
    "Toque em INICIAR para começar 👇")
FRASE_DO_PERFIL = "Concursos públicos do seu estado e da sua área, direto no Telegram. Grátis."

TEXTO_BOAS_VINDAS = (
    "👋 <b>Oi! Eu acompanho concursos públicos por você.</b>\n\n"
    "Leio as publicações do Brasil todo e aviso aqui só o que combina com o que você procura. É grátis.")

# As perguntas do cadastro, na ordem. As mesmas telas servem para mudar um filtro depois
PERGUNTAS = {
    "uf": "📍 <b>Quais estados você quer acompanhar?</b>\n\n"
          "Toque para marcar ou desmarcar. <b>Nacional</b> são os concursos que valem para o país todo.",
    "ar": "🎯 <b>Quais áreas interessam?</b>\n\nMarque quantas quiser, ou deixe em <b>Todas as áreas</b>.",
    "es": "🎓 <b>Vagas de qual escolaridade?</b>\n\n"
          "Marque os níveis que você pode disputar, ou deixe em <b>Qualquer nível</b>.",
    "sal": "💰 <b>Qual o salário mínimo?</b>\n\n"
           "Toque em um valor ou digite outro. Vagas sem salário informado aparecem mesmo assim.",
}
ETAPAS = list(PERGUNTAS)

TEXTO_AJUDA = (
    "🤖 <b>COMO FUNCIONA</b>\n\n"
    "• Quando sai um concurso novo que combina com você, eu aviso na hora.\n"
    f"• <b>{VER_VAGAS}</b> mostra a lista dos que estão com inscrição aberta. Toque no número para ver os detalhes.\n"
    f"• <b>{BUSCAR_BT}</b>: escreva o órgão, o cargo ou a cidade, a qualquer momento. Exemplo: prefeitura niterói\n"
    f"• ⭐ salva a vaga, e eu lembro você {DIAS_LEMBRETE} dias antes de a inscrição fechar.\n"
    "• 📤 manda a vaga para um amigo. 👎 tira a vaga da sua lista.\n"
    f"• <b>{FILTROS_BT}</b> muda estados, áreas, escolaridade e salário. Em <b>{ALERTAS_BT}</b> você escolhe "
    "receber na hora, em um resumo por dia ou pausar.\n"
    "• Concurso com inscrição encerrada não aparece.\n\n"
    "<b>Outros comandos</b>\n"
    "/salario 5000 - define o salário mínimo direto\n"
    "/privacidade - o que eu guardo sobre você\n"
    "/excluir_conta - apagar seus dados\n\n"
    "⚠️ O resumo é feito por IA e pode errar. Confira sempre o edital oficial.")
TEXTO_PRIVACIDADE = (
    "🔒 <b>SEUS DADOS</b>\n\n"
    "Eu guardo só o necessário para enviar os alertas:\n"
    "• seu número de identificação no Telegram\n"
    "• os estados, as áreas, a escolaridade e o salário que você escolheu\n"
    "• quais vagas você já recebeu, salvou ou descartou\n\n"
    "Não guardo seu nome, telefone nem suas mensagens. A IA que lê os concursos "
    "recebe só o texto público das vagas e não tem acesso aos seus dados.\n\n"
    "Para apagar tudo, use /excluir_conta.")


# --- PEÇAS ---
def _botao(nome, acao):
    return InlineKeyboardButton(nome, callback_data=acao)


def _marcavel(nome, marcado, acao):
    return _botao(f"✅ {nome}" if marcado else nome, acao)


def _em_linhas(botoes, por_linha):
    return [botoes[i:i + por_linha] for i in range(0, len(botoes), por_linha)]


def _reais(valor):
    return formatar_reais(valor).removesuffix(",00")


def _quantas(numero, uma, varias):
    return f"{numero} {uma if numero == 1 else varias}"


def teclado_principal():
    """O teclado fixo, que fica no lugar de digitar."""
    return ReplyKeyboardMarkup([[VER_VAGAS, SALVAS_BT], [BUSCAR_BT, FILTROS_BT, AJUDA_BT]], resize_keyboard=True)


def teclado_exclusao():
    return InlineKeyboardMarkup([[_botao("🗑️ Sim, apagar tudo", "excluir:sim"), _botao("Cancelar", "excluir:nao")]])


# --- CADASTRO E FILTROS ---
def _opcoes(etapa, usuario):
    if etapa == "uf":
        siglas = [_marcavel(uf, uf in usuario.estados, f"uf:{uf}") for uf in ESTADOS if uf != "BR"]
        return _em_linhas(siglas, 5) + [[_marcavel("🇧🇷 Nacional", "BR" in usuario.estados, "uf:BR")]]
    if etapa == "ar":
        areas = [_marcavel(nome, c in usuario.areas, f"ar:{c}") for c, nome in AREAS.items()]
        return [[_marcavel("Todas as áreas", not usuario.areas, "ar:todas")]] + _em_linhas(areas, 2)
    if etapa == "es":
        niveis = [_marcavel(nome, c in usuario.escolaridades, f"es:{c}") for c, nome in ESCOLARIDADES.items()]
        return [[_marcavel("Qualquer nível", not usuario.escolaridades, "es:todas")]] + _em_linhas(niveis, 2)
    valores = [_marcavel(_reais(v) if v else "Qualquer valor", usuario.configurado and usuario.salario_minimo == v, f"sal:{v}")
               for v in SALARIOS_SUGERIDOS]
    return _em_linhas(valores, 2) + [[_botao("✏️ Outro valor", "sal:outro")]]


def _navegacao(etapa, usuario):
    if usuario.configurado:
        return [_botao("⬅️ Voltar", "ir:filtros") if etapa == "sal" else _botao("✔️ Pronto", f"{etapa}:ok")]
    posicao = ETAPAS.index(etapa)
    botoes = [_botao("⬅️ Voltar", f"ir:{ETAPAS[posicao - 1]}")] if posicao else []
    return botoes + ([_botao("Continuar ➡️", f"{etapa}:ok")] if etapa != ETAPAS[-1] else [])


def tela(etapa, usuario):
    """Uma pergunta, no cadastro ou para mudar o filtro depois: (texto, botões)."""
    texto = PERGUNTAS[etapa]
    if not usuario.configurado:
        texto = f"<i>Passo {ETAPAS.index(etapa) + 1} de {len(ETAPAS)}</i>\n{texto}"
        if etapa == ETAPAS[0] and not usuario.estados:
            texto = f"{TEXTO_BOAS_VINDAS}\n\n{texto}"
    return texto, InlineKeyboardMarkup([*_opcoes(etapa, usuario), _navegacao(etapa, usuario)])


def _escolhas(usuario):
    estados = ", ".join(ESTADOS[uf] for uf in ESTADOS if uf in usuario.estados) or "nenhum"
    areas = ", ".join(AREAS[a] for a in AREAS if a in usuario.areas) or "Todas"
    niveis = ", ".join(ESCOLARIDADES[n] for n in ESCOLARIDADES if n in usuario.escolaridades) or "Qualquer nível"
    salario = _reais(usuario.salario_minimo) if usuario.salario_minimo else "Qualquer valor"
    return (f"📍 <b>Estados:</b> {escape(estados)}\n"
            f"🎯 <b>Áreas:</b> {escape(areas)}\n"
            f"🎓 <b>Escolaridade:</b> {escape(niveis)}\n"
            f"💰 <b>Salário mínimo:</b> {salario}")


def texto_filtros(usuario):
    if not usuario.recebe_alertas:
        situacao = "pausados (os lembretes das vagas salvas continuam)"
    else:
        situacao = f"um resumo por dia, às {HORARIO_AVISOS[0]}h" if usuario.resumo_diario else "na hora"
    return f"⚙️ <b>SEUS FILTROS</b>\n\n{_escolhas(usuario)}\n🔔 <b>Alertas:</b> {situacao}"


def tela_filtros(usuario):
    return texto_filtros(usuario), InlineKeyboardMarkup([
        [_botao(ESTADOS_BT, "ir:uf"), _botao(AREAS_BT, "ir:ar")],
        [_botao(ESCOLARIDADE_BT, "ir:es"), _botao(SALARIO_BT, "ir:sal")],
        [_botao(ALERTAS_BT, "ir:alertas")],
        [_botao(VER_VAGAS, "li:0")]])


def tela_alertas(usuario):
    ativos, resumo = usuario.recebe_alertas, usuario.resumo_diario
    texto = ("🔔 <b>Como você quer receber os concursos novos?</b>\n\n"
             "Os lembretes das vagas salvas chegam de qualquer jeito.")
    return texto, InlineKeyboardMarkup([
        [_marcavel("Na hora em que saem", ativos and not resumo, "alertas:1")],
        [_marcavel(f"Um resumo por dia, às {HORARIO_AVISOS[0]}h", ativos and resumo, "alertas:dia")],
        [_marcavel("Pausar os alertas", not ativos, "alertas:0")],
        [_botao("⬅️ Voltar", "ir:filtros")]])


def texto_configurado(usuario):
    return (
        f"🎉 <b>Tudo pronto!</b>\n\n{_escolhas(usuario)}\n\n"
        "Já estou lendo os concursos abertos. A lista dos primeiros que combinarem chega aqui sozinha "
        "nos próximos minutos.")


# --- LISTAS DE VAGAS ---
def _item(numero, vaga, marcar_salva=True):
    """Três linhas por vaga, para bater o olho."""
    detalhes = [limpo(vaga.dados.get("cargo_principal") or vaga.cargo, 45, "Vários cargos")]
    if vaga.salario_maximo:
        detalhes.append(f"até {_reais(vaga.salario_maximo)}")
    detalhes.append(onde(vaga, limite=3))
    prazo = f"⏳ {quanto_falta(vaga.fim)}" if vaga.fim else "⏳ prazo no edital"
    marca = " 👎" if vaga.descartada else " ⭐" if marcar_salva and vaga.salva else ""
    return (f"<b>{numero}. {limpo(vaga.orgao, 60)}</b>{marca}\n"
            f"{' · '.join(detalhes)}\n{prazo}{'' if vaga.principal else ' · várias áreas'}")


def destino(origem, inicio, termo=""):
    """Para onde um botão leva: 'li:5' (lista), 'sv:0' (salvas) ou 'bu:0:prefeitura niteroi' (busca)."""
    return f"{origem}:{inicio}:{termo}" if termo else f"{origem}:{inicio}"


def _lista(titulo, pagina, rodape, origem, termo="", atualizar=False):
    primeira, ultima = pagina.inicio + 1, pagina.inicio + len(pagina.vagas)
    if pagina.total > len(pagina.vagas):
        titulo += f" · {primeira} a {ultima}"
    aqui = destino(origem, pagina.inicio, termo)
    itens = [_item(n, v, marcar_salva=origem != "sv") for n, v in enumerate(pagina.vagas, primeira)]
    numeros = [_botao(str(n), f"vg:{v.id}:{aqui}") for n, v in enumerate(pagina.vagas, primeira)]
    paginas = []
    if pagina.inicio:
        paginas.append(_botao("⬅️ Anteriores", destino(origem, max(pagina.inicio - VAGAS_POR_PAGINA, 0), termo)))
    if ultima < pagina.total:
        paginas.append(_botao("Próximas ➡️", destino(origem, ultima, termo)))
    linhas = [numeros, paginas, [_botao("🔄 Atualizar", aqui)] if atualizar else []]
    return "\n\n".join([titulo, *itens, rodape]), InlineKeyboardMarkup([l for l in linhas if l])


TOQUE = "👇 Toque no número para ver os detalhes."


def _filtros_rapidos():
    return InlineKeyboardMarkup([[_botao(ESTADOS_BT, "ir:uf"), _botao(AREAS_BT, "ir:ar")]])


def tela_lista(pagina, aviso=None):
    """A lista das vagas abertas da pessoa: (texto, botões). aviso: linha a mais no topo."""
    lendo = f"🧠 Lendo mais {pagina.em_analise} que podem combinar com você." if pagina.em_analise else ""
    if not pagina.vagas:
        if lendo:
            return f"⏳ Ainda não tenho vaga pronta para mostrar.\n\n{lendo}", InlineKeyboardMarkup(
                [[_botao("🔄 Atualizar", "li:0")]])
        return "💤 Nenhuma vaga aberta com esses filtros agora. Quando sair, eu aviso.", _filtros_rapidos()
    titulo = f"📋 <b>{_quantas(pagina.total, 'vaga aberta', 'vagas abertas')} para você</b>"
    if aviso:
        titulo = f"{aviso}\n\n{titulo}"
    return _lista(titulo, pagina, f"{TOQUE}\n{lendo}" if lendo else TOQUE, "li", atualizar=bool(lendo))


def tela_salvas(pagina):
    if not pagina.vagas:
        return ("⭐ <b>Nenhuma vaga salva aberta.</b>\n\nAbra uma vaga da lista e toque em <b>⭐ Salvar e me lembrar</b>: "
                f"ela fica guardada aqui e eu lembro você {DIAS_LEMBRETE} dias antes de a inscrição fechar.",
                InlineKeyboardMarkup([[_botao(VER_VAGAS, "li:0")]]))
    return _lista(f"⭐ <b>{_quantas(pagina.total, 'vaga salva', 'vagas salvas')}</b>", pagina,
                  f"⏰ Lembro você {DIAS_LEMBRETE} dias antes de a inscrição fechar.", "sv")


TEXTO_BUSCA = ("🔍 <b>O que você procura?</b>\n\nEscreva o órgão, o cargo ou a cidade. Exemplos:\n"
               "• prefeitura niterói\n• enfermeiro\n• professor bahia")


def tela_busca(pagina, termo):
    if not termo:
        return TEXTO_BUSCA, None
    if not pagina.vagas:
        return (f"🔍 <b>Nenhum concurso aberto com “{escape(termo)}”.</b>\n\nTente menos palavras. Eu procuro nos estados que "
                f"acompanho hoje: se for de outro, inclua em <b>{ESTADOS_BT}</b> e busque de novo daqui a alguns minutos.",
                InlineKeyboardMarkup([[_botao(ESTADOS_BT, "ir:uf")]]))
    return _lista(f"🔍 <b>{_quantas(pagina.total, 'concurso aberto', 'concursos abertos')} com “{escape(termo)}”</b>",
                  pagina, TOQUE, "bu", termo)


def tela_resumo(vagas):
    """O resumo diário: só o que saiu de novo."""
    mostradas = vagas[:VAGAS_NO_RESUMO]
    rodape = TOQUE
    if len(vagas) > len(mostradas):
        rodape = f"E mais {len(vagas) - len(mostradas)} na lista completa.\n{TOQUE}"
    texto = "\n\n".join([f"📬 <b>Resumo de hoje: {_quantas(len(vagas), 'concurso novo', 'concursos novos')} para você</b>",
                         *(_item(n, v) for n, v in enumerate(mostradas, 1)), rodape])
    numeros = [_botao(str(n), f"vg:{v.id}:li:0") for n, v in enumerate(mostradas, 1)]
    return texto, InlineKeyboardMarkup([*_em_linhas(numeros, 5), [_botao("🔎 Ver a lista completa", "li:0")]])


AVISO_DESCARTADA = "👎 Certo, não mostro mais essa vaga."


def tela_descartada(orgao, vaga_id):
    """O que sobra de um alerta depois do 👎."""
    return (f"👎 <b>{limpo(orgao, 60)}</b> não aparece mais para você.",
            InlineKeyboardMarkup([[_botao("↩️ Desfazer", f"des:{vaga_id}")]]))


def com_desfazer(tela, orgao, vaga_id, voltar):
    """A lista, com a chance de voltar atrás na vaga que acabou de sair dela."""
    texto, teclado = tela
    linhas = teclado.inline_keyboard if teclado else ()
    return texto, InlineKeyboardMarkup([*linhas, [_botao(f"↩️ Desfazer 👎 {orgao[:30]}", f"des:{vaga_id}:{voltar}")]])


AVISO_PRIMEIRAS = "🎉 <b>Suas primeiras vagas chegaram!</b>"
AVISO_FIM = "✅ <b>Terminei de ler os concursos abertos.</b>"


def tela_fim_da_leitura(pagina, ja_recebeu_lista):
    if not pagina.vagas:
        return (f"{AVISO_FIM}\n\nNenhum combina com seus filtros agora. Você pode incluir mais estados ou áreas, "
                "ou esperar: quando sair um, eu aviso.", _filtros_rapidos())
    if not ja_recebeu_lista:
        return tela_lista(pagina, AVISO_FIM)
    achei = _quantas(pagina.total, "aberto combina", "abertos combinam")
    return (f"{AVISO_FIM}\n\nNo total, {achei} com você. Quando sair concurso novo, eu aviso.",
            InlineKeyboardMarkup([[_botao("🔎 Ver a lista", "li:0")]]))


VAGA_ENCERRADA = "As inscrições dessa vaga já encerraram."


def aviso_salva(prazo):
    """O que aparece por cima da tela ao salvar (até 200 caracteres)."""
    if prazo is None:
        return "⭐ Salva! Essa vaga não informa o prazo, então confira o edital."
    dias = (prazo - hoje()).days
    if dias == 0:
        return "⭐ Salva! Atenção: a inscrição fecha hoje."
    if dias <= DIAS_LEMBRETE:
        return f"⭐ Salva! {quanto_falta(prazo).capitalize()} para fechar. Lembro você amanhã."
    return f"⭐ Salva! Lembro você {DIAS_LEMBRETE} dias antes de fechar."


def texto_admin(numeros, fontes_com_erro, ia_em_descanso, analises_hoje):
    ultima = numeros["ultima_coleta"]
    if ultima:
        ultima = ultima.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M")
    linhas = [
        "🛠️ <b>PAINEL DO ADMINISTRADOR</b>\n",
        f"👥 Usuários: {numeros['usuarios']} ({numeros['recebendo']} recebendo alertas)",
        f"📚 Vagas abertas: {numeros['abertas']} ({numeros['analisadas']} analisadas)",
        f"⭐ Vagas salvas: {numeros['salvas']}",
        f"📨 Entregas: {numeros['enviados']} feitas, {numeros['falhas']} com falha",
        f"🧠 Análises hoje: {analises_hoje}/{ANALISES_POR_DIA}" + (" (pausada pelo limite do Gemini)" if ia_em_descanso else ""),
        f"🕒 Última coleta: {ultima or 'nunca'}",
    ]
    linhas += [f"⚠️ {escape(origem)}: {escape(erro[:150])}" for origem, erro in fontes_com_erro.items()]
    return "\n".join(linhas)
