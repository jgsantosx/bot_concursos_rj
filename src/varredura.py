"""
O trabalho de fundo, em três etapas independentes:

1. coletar: lê as páginas dos estados que alguém acompanha e guarda as vagas abertas.
2. analisar: uma vaga por vez, manda o texto público para a IA e guarda o resultado.
3. distribuir: o banco cruza vagas e preferências, e cada pessoa recebe as dela.

À parte, avisar_do_dia() lembra quem salvou uma vaga que está para fechar e envia o resumo
de quem prefere uma mensagem por dia.

Tudo que espera rede, banco ou PDF roda em asyncio.to_thread: assim o bot continua
respondendo a todo mundo enquanto trabalha.
"""
import asyncio
from datetime import datetime, timedelta
from uuid import uuid4

from config.settings import (ANALISES_POR_DIA, DESCANSO_COTA_MINUTOS, HORARIO_AVISOS, INTERVALO_HORAS,
                             MAX_TENTATIVAS_ANALISE, REGIOES, VAGAS_POR_PAGINA)
from src import banco, menu, oportunidades, usuarios
from src.inteligencia import CotaExcedida, analisar_vaga, analise_pendente, modelo_em_uso
from src.logger import registrar_log
from src.notificador import NOVIDADE, UsuarioBloqueou, cabecalho_do_lembrete, enviar, enviar_alerta
from src.scraper import buscar_vagas, extrair_texto_da_pagina
from src.scraper_extra import buscar_vagas_extra, ja_publicada

DONO = uuid4().hex  # identifica esta cópia do bot na trava do banco
_coletando = asyncio.Lock()
_processando = asyncio.Lock()
_ia_descansa_ate = datetime.min
fontes_com_erro = {}  # origem -> erro da última leitura, para o painel do administrador


def ia_em_descanso():
    return datetime.now() < _ia_descansa_ate


# --- 1. COLETA ---
async def coletar():
    """Lê as páginas necessárias que ainda não foram lidas nas últimas horas."""
    if _coletando.locked():
        return
    async with _coletando:
        await _com_trava("coleta", _coletar)


async def _com_trava(nome, tarefa):
    """Roda a tarefa se nenhuma outra cópia do bot estiver nela, e solta a trava ao terminar."""
    if not await asyncio.to_thread(banco.pegar_trava, nome, DONO):
        registrar_log(f"Outra cópia do bot está cuidando de: {nome}.", "SISTEMA")
        return
    try:
        await tarefa()
    finally:
        await asyncio.to_thread(banco.soltar_trava, nome, DONO)


async def _coletar():
    await asyncio.to_thread(oportunidades.encerrar_vencidas)
    estados = await asyncio.to_thread(usuarios.estados_em_uso)
    em_dia = await asyncio.to_thread(oportunidades.origens_em_dia, INTERVALO_HORAS)

    for regiao, ufs in REGIOES.items():
        if estados.intersection(ufs) and f"pci:{regiao}" not in em_dia:
            await _ler_fonte(f"pci:{regiao}", buscar_vagas, regiao)
    # Depois do PCI, para reconhecer o que já veio de lá
    for uf in sorted(estados):
        if f"cnb:{uf}" not in em_dia:
            await _ler_fonte(f"cnb:{uf}", _buscar_so_ineditas, uf)


def _buscar_so_ineditas(uf):
    abertas = oportunidades.orgaos_abertos(uf, "pci:")
    return [v for v in buscar_vagas_extra(uf) if uf in v["estados"] and not ja_publicada(v, abertas)]


async def _ler_fonte(origem, buscar, alvo):
    """Uma fonte fora do ar não derruba as outras e é lida de novo na próxima rodada."""
    try:
        itens = await asyncio.to_thread(buscar, alvo)
        novas = await asyncio.to_thread(oportunidades.salvar_coleta, origem, itens)
        fontes_com_erro.pop(origem, None)
        registrar_log(f"Coleta {origem}: {len(itens)} abertas, {novas} inéditas.", "SISTEMA")
    except Exception as e:
        fontes_com_erro[origem] = str(e)
        registrar_log(f"Coleta {origem} falhou: {e}", "ERRO")


# --- 2 e 3. ANÁLISE E DISTRIBUIÇÃO ---
async def processar(bot):
    """Analisa a próxima vaga da fila e entrega os alertas que estiverem prontos."""
    if _processando.locked():
        return
    async with _processando:
        async def tarefa():
            await analisar_proxima()
            await distribuir(bot)
            await dar_boas_vindas(bot)
        await _com_trava("processamento", tarefa)


async def analisar_proxima():
    """Analisa uma vaga. A IA só recebe o texto público dela, nunca dados de quem vai receber."""
    global _ia_descansa_ate
    if ia_em_descanso() or await asyncio.to_thread(oportunidades.analises_hoje) >= ANALISES_POR_DIA:
        return
    vaga = await asyncio.to_thread(oportunidades.proxima_para_analisar)
    if vaga is None:
        return

    texto, modelo = f"TÍTULO: {vaga.titulo}\nCARGO: {vaga.cargo or '?'}\nNÍVEL: {vaga.nivel or '?'}", modelo_em_uso()
    try:
        texto += "\n" + await asyncio.to_thread(extrair_texto_da_pagina, vaga.url)
        dados = await analisar_vaga(texto)
    except CotaExcedida:
        _ia_descansa_ate = datetime.now() + timedelta(minutes=DESCANSO_COTA_MINUTOS)
        registrar_log(f"Limite do Gemini atingido. Volto em {DESCANSO_COTA_MINUTOS} minutos.", "AVISO")
        return
    except Exception as e:
        falhas = await asyncio.to_thread(oportunidades.registrar_falha_analise, vaga.id)
        registrar_log(f"Vaga não analisada ({falhas}/{MAX_TENTATIVAS_ANALISE}): {vaga.titulo[:60]}: {e}", "AVISO")
        if falhas < MAX_TENTATIVAS_ANALISE:
            return
        dados, modelo = analise_pendente(), "sem-ia"  # já esperou demais: segue para conferir na mão

    await asyncio.to_thread(oportunidades.salvar_analise, vaga.id, dados, texto, modelo)
    registrar_log(f"Vaga analisada: {vaga.titulo[:60]}", "IA")


async def entregar(bot, usuario_id, chat_id, vaga):
    """Envia um alerta a uma pessoa, no máximo uma vez. Devolve True se chegou."""
    if not await asyncio.to_thread(oportunidades.reservar_entrega, usuario_id, vaga.id):
        return False
    try:
        enviada = await enviar_alerta(bot, chat_id, vaga, NOVIDADE)
    except UsuarioBloqueou:
        await asyncio.to_thread(oportunidades.concluir_entrega, usuario_id, vaga.id, False)
        await asyncio.to_thread(usuarios.desativar, usuario_id)
        raise
    await asyncio.to_thread(oportunidades.concluir_entrega, usuario_id, vaga.id, enviada)
    return enviada


async def distribuir(bot):
    """Entrega os concursos novos a quem combina."""
    bloqueados = set()
    for usuario_id, chat_id, vaga in await asyncio.to_thread(oportunidades.alertas_pendentes):
        if usuario_id in bloqueados:
            continue
        try:
            await entregar(bot, usuario_id, chat_id, vaga)
        except UsuarioBloqueou:
            bloqueados.add(usuario_id)
        await asyncio.sleep(0.05)  # o Telegram aceita cerca de 30 mensagens por segundo


async def dar_boas_vindas(bot):
    """
    A quem acabou de chegar, mostra a lista das primeiras vagas assim que ela enche uma
    página (ou depois de alguns minutos, com o que houver) e avisa quando tudo foi lido,
    principalmente se nada combinou.
    """
    em_dia = None
    for usuario_id, chat_id, estados, ja_tem_lista, esperou in await asyncio.to_thread(usuarios.aguardando_primeira_leitura):
        if em_dia is None:
            em_dia = await asyncio.to_thread(oportunidades.origens_em_dia, 24)
        paginas = {f"pci:{regiao}" for regiao, ufs in REGIOES.items() if set(ufs).intersection(estados)}
        lista = await asyncio.to_thread(oportunidades.listar, usuario_id)
        if paginas <= em_dia and not lista.em_analise:
            marcar, tela = usuarios.marcar_primeira_leitura, menu.tela_fim_da_leitura(lista, ja_tem_lista)
        elif not ja_tem_lista and lista.total and (esperou or lista.total >= VAGAS_POR_PAGINA):
            marcar, tela = usuarios.marcar_primeira_lista, menu.tela_lista(lista, menu.AVISO_PRIMEIRAS)
        else:
            continue
        if await asyncio.to_thread(marcar, usuario_id):
            try:
                await enviar(bot, chat_id, *tela)
            except UsuarioBloqueou:
                await asyncio.to_thread(usuarios.desativar, usuario_id)


# --- LEMBRETES E RESUMO DIÁRIO ---
async def avisar_do_dia(bot):
    """Só de dia: ninguém quer isso de madrugada."""
    das, ate = HORARIO_AVISOS
    if das <= banco.agora().hour < ate:
        async def tarefa():
            await _lembrar(bot)
            await _enviar_resumos(bot)
        await _com_trava("avisos", tarefa)


async def _enviar_resumos(bot):
    """Uma mensagem por dia com o que saiu de novo. Dia sem novidade não tem mensagem."""
    for usuario_id, chat_id in await asyncio.to_thread(usuarios.aguardando_resumo):
        if not await asyncio.to_thread(usuarios.marcar_resumo, usuario_id, banco.hoje()):
            continue
        novas = await asyncio.to_thread(oportunidades.novidades_do_resumo, usuario_id)
        if not novas:
            continue
        try:
            enviado = await enviar(bot, chat_id, *menu.tela_resumo(novas))
        except UsuarioBloqueou:
            enviado = False
            await asyncio.to_thread(usuarios.desativar, usuario_id)
        if enviado:
            await asyncio.to_thread(oportunidades.concluir_resumo, usuario_id, novas)
        else:
            await asyncio.to_thread(usuarios.marcar_resumo, usuario_id, None)
        await asyncio.sleep(0.05)


async def _lembrar(bot):
    for usuario_id, chat_id, vaga in await asyncio.to_thread(oportunidades.lembretes_pendentes):
        if not await asyncio.to_thread(oportunidades.marcar_lembrete, usuario_id, vaga.id, vaga.fim):
            continue
        try:
            if not await enviar_alerta(bot, chat_id, vaga, cabecalho_do_lembrete(vaga)):
                await asyncio.to_thread(oportunidades.marcar_lembrete, usuario_id, vaga.id, None)
        except UsuarioBloqueou:
            await asyncio.to_thread(oportunidades.marcar_lembrete, usuario_id, vaga.id, None)
            await asyncio.to_thread(usuarios.desativar, usuario_id)
        await asyncio.sleep(0.05)
