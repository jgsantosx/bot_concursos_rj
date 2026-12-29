# Relatório de QA — `bot_concursos_rj`, versão SaaS (`main`) — 28/12/2026

Agente: `qa-devops`. Análise da versão SaaS (para vários usuários), que virou a `main` em 28/12/2026
(commits `d0690ea` + `9ab54fe`). A análise anterior, da versão de um usuário só, está em
`relatorio-main-2026-12-18.md`.

---

## 1. Resumo

| Item | Resultado |
|---|---|
| Testes (pytest) no Linux (python:3.13-slim) + PostgreSQL 18 | **153/153 ✅ em 3 rodadas** |
| Testes no Windows + PostgreSQL 18 | 3 de 5 rodadas com 153/153; nas outras 2, **1 teste instável** falhou (S4) |
| Teste instável rodando sozinho no Windows | 5/5 ✅ |
| Auditoria de dependências (`pip-audit`, 46 pacotes) | **5 vulnerabilidades** (eram 50 na versão anterior); 3 são regressões simples (S3) |
| Banco usado agora pelo Render (conferido só lendo) | ✅ todas as tabelas da SaaS, com dados |
| Banco que o Render usava antes | ❌ incompatível: `usuarios` ou `oportunidades` sem a coluna `id` (S1) |
| Deploy no Render | ✅ no ar desde 21:01 de 28/12, depois de corrigir a configuração (S1) |
| Teste de ponta a ponta (Telegram, Gemini, sites) | ⏸ não executado; só observei o deploy e li o banco |

**Conclusão: APTA COM RESSALVAS.** Os testes passam e o bot está no ar no Render, coletando no banco
certo. Falta confirmar uma conversa real no Telegram. Em seguida, corrigir as dependências (S3) e repor
as proteções da versão anterior (S2).

---

## 2. Método

- Código da `main` lido nos pontos de risco: banco, trava, coleta, PDF, IA, log e servidor HTTP.
- Dependências da versão SaaS instaladas num venv separado (fora do projeto).
- Banco de teste: container descartável `postgres:18-alpine`; cada teste usa um schema próprio,
  apagado no final (como o `conftest.py` da própria suíte define).
- Os testes não acessaram o `.env`, o Neon de produção, o Telegram, o Gemini nem os sites.
- Depois do deploy, com autorização: painel do Render pelo navegador (sem abrir os valores das
  variáveis), consulta **somente leitura** à estrutura e às datas do banco do `.env` e chamadas de
  leitura ao Telegram (`getMe`, `getWebhookInfo`).

---

## 3. Achados

### S1 — Alta — Configuração do Render (resolvido em 28/12)
- **Evidência:** o deploy de `9ab54fe` terminou, mas o bot caía na partida, em ciclo ("Instance failed:
  Exited with status 1"):
  - `TELEGRAM_TOKEN` era de um bot antigo e o Telegram o recusava (`telegram.error.InvalidToken`);
  - `DATABASE_URL` apontava para um banco em que `usuarios` ou `oportunidades` não tem a coluna `id`:
    a criação das tabelas da SaaS falhava (`column "id" referenced in foreign key constraint does not exist`);
  - health check vazio e sem `PYTHON_VERSION` (o Render usava o 3.13.4).
- **Correção aplicada:** token e banco iguais aos do `.env` (o usuário colou e salvou), health check em `/`,
  `PYTHON_VERSION=3.13.14` e `PYTHONUNBUFFERED=1`.
- **Verificação:** "Deploy live" às 21:01; build com Python 3.13.14; `/` responde 200; coletas `pci:sudeste`
  (21:01:59) e `cnb:RJ` (21:02:01) gravadas no banco; Telegram sem webhook e com 0 updates pendentes.
- **Ainda vale:** `/` responde mesmo com o bot do Telegram parado; repor um `/health` real (S2).

### S2 — Média — Proteções da versão anterior que não existem na SaaS
| Proteção (versão anterior) | Na SaaS | Risco |
|---|---|---|
| `/health` com estado real (event loop, varredura presa) | Só `/` | Bot travado continua "saudável" |
| Limites por transação no PostgreSQL (`lock_timeout`, `statement_timeout`) e keepalive TCP | Não há | Uma conexão presa com o Neon pode prender uma etapa por muito tempo |
| PDF lido em processo separado, com limite de tempo, tamanho (20 MB) e download (60 s) | PDF baixado inteiro na memória (só 20 s por leitura de rede) e lido na mesma thread | PDF grande ou patológico pode travar a coleta ou estourar a memória do plano Free |
| Sanitização de token/chave/senha nos logs | Não há (`src/logger.py`) | **Visto em 28/12:** o token recusado apareceu inteiro no log do Render (mensagem do `InvalidToken`) |
| Encerramento gracioso (sinais tratados, nada novo começa depois do SIGTERM) | Padrão do python-telegram-bot | Coleta interrompida no meio em deploy; entregas presas em `enviando` voltam a valer em 10 min (pode duplicar, não perde) |
| Saída no Windows com emoji protegida | Não (mesmo problema A3 da análise anterior) | **Reproduzido em 28/12:** com a saída redirecionada no Windows, `registrar_log` quebra (`UnicodeEncodeError`) |

A versão anterior está preservada localmente (branch `backup/main-local-2026-12-28`) e pode servir de
referência para portar essas proteções, uma por vez, com testes.

### S3 — Média — Dependências
| Pacote | Versão | Corrigido em | Observação |
|---|---|---|---|
| flask | 3.1.2 | 3.1.3 | **Regressão**: a versão anterior já usava 3.1.3 |
| requests | 2.32.5 | 2.33.0 | **Regressão**: a versão anterior já usava 2.33.0 |
| python-dotenv | 1.2.1 | 1.2.2 | **Regressão**: a versão anterior já usava 1.2.2 |
| pdfminer.six | 20251107 | 20251230 | Fixado pelo pdfplumber 0.11.8; atualizar para pdfplumber ≥ 0.11.9 |
| pillow | 13.0.0 | — | CVE-2026-137940, ainda sem versão corrigida |

Melhora grande em relação à versão anterior: pillow 13, cryptography 51 e soupsieve 4 já resolvem 46
das 50 vulnerabilidades apontadas em 18/12.

### S4 — Baixa — Teste instável no Windows
- `tests/test_painel.py::test_se_a_gravacao_falha_avisa_e_volta_ao_que_esta_no_banco` falhou em 2 de 5
  rodadas completas no Windows (`KeyError: 'text'`); passa 5/5 sozinho e 3/3 no Linux.
- **Causa provável [HIPÓTESE]:** o auxiliar `ao_vivo` espera um tempo fixo (`asyncio.sleep(0.05)`) antes
  de parar o bot; com a máquina carregada, a mensagem de erro chega depois.
- **Correção:** esperar pela condição (a mensagem esperada) com prazo, em vez de um tempo fixo.

### S5 — Baixa — Outros pontos
- `src/scraper.py:163-169` lê só o primeiro `.pdf` da página ("o primeiro geralmente é o principal"), como no
  achado A6 da análise anterior.
- `keep_alive.py` chama `app.run` sem `load_dotenv=False`: o Flask relê o `.env` por conta própria
  (corrigido na versão anterior).
- Aviso de depreciação do python-telegram-bot (`retry_after` passará a ser `timedelta`).
- No Render, a saída do `print` fica no buffer e as mensagens do bot só aparecem quando o processo
  termina; resolvido com `PYTHONUNBUFFERED=1` no Render.
- `Documentacao_Bot_Concursos.pdf` descreve a versão de um usuário só (o README já avisa).

---

## 4. Achados da análise anterior, conferidos na SaaS

| Achado (18/12) | Situação em 28/12 | Evidência |
|---|---|---|
| A1 divergência GitHub × local | Resolvido | Merge de 28/12 (`9ab54fe`), em produção no Render |
| A2 dependências vulneráveis | Parcial | 46 de 50 resolvidas; ver S3 |
| A3 log quebra no Windows | Continua | Reproduzido com `src/logger.py` da SaaS |
| A4 ano da data deduzido pela IA | A verificar | **[HIPÓTESE]**; exige chamadas reais ao Gemini |
| A5 sem CI | Continua | Não há `.github/` |
| A6 primeiro PDF da página | Continua | `src/scraper.py:163-169` |
| A7 palavras-chave do PCI inertes | Não se aplica | `PALAVRAS_CHAVE` não existe mais |
| A8 entradas do painel | Resolvido | `interpretar_valor`: "3500.50" → 3500,5; "nan", "inf" e "-100" recusados; `allowed_updates` não inclui mensagem editada |
| A9 outros | Parcial | A trava usa o relógio do banco (`CURRENT_TIMESTAMP`) e as datas do usuário seguem São Paulo (`banco.agora()`); o servidor de desenvolvimento do Flask e o link do botão vindo da IA continuam |

## 5. Banco de dados

- **Banco usado agora pelo Render** (o mesmo do `.env`; conferido em 28/12, só lendo): todas as tabelas
  da SaaS existem, com as colunas do código e com dados.
- **Banco que o Render usava antes:** tem `usuarios` ou `oportunidades` sem a coluna `id`, e a SaaS não
  consegue criar as tabelas que dependem delas. Não foi aberto; não usar sem migrar.
- A DDL da SaaS usa `CREATE TABLE IF NOT EXISTS` e `ADD COLUMN IF NOT EXISTS`: não apaga nada, mas também
  não corrige uma tabela antiga com outro formato.
- A tabela `historico_vagas` da versão anterior não é usada pela SaaS e continua no banco, intacta.
- Trava entre cópias do bot: tabela `trava_varredura` (10 min), compatível com o pooler do Neon.

## 6. Não executado

| Item | Motivo |
|---|---|
| Conversa real com o bot no Telegram | Exige mandar mensagens pelo bot |
| Chamadas reais ao Gemini e aos sites fora do bot | Produção; só observei as coletas do bot |
| Fluxo real de cadastro e painel com várias pessoas | Exige pessoas no Telegram |

## 7. Próximos passos

| Prioridade | Ação | Responsável |
|---|---|---|
| P0 | Mandar `/start` ao bot e conferir uma conversa | Usuário |
| P1 | Subir flask 3.1.3, requests 2.33.0, python-dotenv 1.2.2 e pdfplumber ≥ 0.11.9 | `engenheiro-revisor` |
| P1 | Repor `/health` real e os limites do PDF | `engenheiro-revisor` + `qa-devops` |
| P2 | Limites por transação no PostgreSQL, sanitização do log e saída segura no Windows | `engenheiro-revisor` |
| P2 | Corrigir o teste instável (S4) e criar CI no GitHub Actions | `qa-devops` |
