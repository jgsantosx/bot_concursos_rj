# Relatório de QA — `bot_concursos_rj` (branch `main`) — 18/12/2026

> **Situação em 28/12/2026:** esta análise é da versão de um usuário só (fases 1 a 3.5.1). Em 28/12 a
> versão SaaS virou a `main`; a versão analisada aqui ficou preservada localmente na branch
> `backup/main-local-2026-12-28`. A divergência do achado A1 foi resolvida, e a maior parte das
> dependências do A2 foi atualizada na SaaS. Veja `relatorio-saas-2026-12-28.md`.

Agente: `qa-devops`. Análise completa do projeto: código, testes, dependências, segurança e operação.
Nada foi alterado no código; o único arquivo criado é este relatório.

---

## 1. Resumo da execução

| Item | Resultado |
|---|---|
| Testes offline, Windows + SQLite | **391 testes: 328 ✅, 0 ❌, 63 ⏸ pulados** (os que exigem PostgreSQL) |
| Testes offline, Windows + PostgreSQL 18 via PgBouncer (modo transação) | **391: 390 ✅, 0 ❌, 1 ⏸** (teste só de Linux) |
| Testes offline, Linux (python:3.13-slim) + SQLite | **391: 329 ✅, 0 ❌, 62 ⏸** (os que exigem PostgreSQL) |
| Testes offline, Linux + PostgreSQL 18 via PgBouncer | **391: 391 ✅, 0 ❌, 0 ⏸** |
| Diagnóstico local (`self_check.py`) | **12/12 ✅** |
| Auditoria de dependências (`pip-audit`) | **50 vulnerabilidades distintas em 4 pacotes** (pillow, cryptography, soupsieve, pdfminer.six) |
| Análise estática (`ruff`) | Nenhum erro real (nomes indefinidos, sintaxe). Só limpeza: imports e f-strings sem uso |
| Segredos no repositório e no GitHub (README e PDF publicados) | Nenhum segredo real; as URLs com senha são exemplos (`<usuario>:<senha>`) |
| Integrações reais (Telegram, Gemini, Neon, sites) | ⏸ não executadas (produção; fora do escopo de uma análise sem autorização) |

**Conclusão: APTA COM RESSALVAS** para o próximo ambiente (deploy no Render). O código está sólido e
os testes passam. As ressalvas são operacionais (seção 5, A1) e de dependências (A2), e precisam ser
resolvidas antes do deploy.

---

## 2. Escopo, premissas e método

- Alvo confirmado pelo usuário: o `bot_concursos_rj`. Outros projetos da máquina ficaram fora.
- Não existe `docs/especificacao/`: a referência funcional é o `README.md` e o histórico das fases.
- Ambiente de análise: Windows 11, Python 3.13.14 (`.venv` do projeto), Docker Desktop.
- Ferramentas de análise (`pip-audit` 2.10.1, `ruff` 0.17.8) instaladas num venv **separado**, fora do
  projeto; o `.venv` e o `requirements.txt` não foram tocados.
- Banco de teste: containers descartáveis `postgres:18-alpine` + `edoburu/pgbouncer` (modo transação,
  como o pooler do Neon), só em `127.0.0.1`, removidos ao final.
- Nenhum acesso ao Neon de produção, ao Telegram, ao Gemini ou ao Render.

---

## 3. Estrutura analisada

| Camada | Arquivos | Observação |
|---|---|---|
| Orquestração | `main.py` (647 linhas) | Bot Telegram (PTB 22.5), agendador, varredura, encerramento gracioso |
| Coleta | `src/scraper.py`, `src/scraper_extra.py`, `src/urls.py`, `src/leitor_pdf.py` | PCI Concursos + Concursos no Brasil; PDF lido em processo separado |
| IA | `src/inteligencia.py` | Gemini via `google-genai` 3.6.1, prazo de 180 s, validação do JSON |
| Regra de negócio | `src/matching.py`, `src/analise_oportunidade.py` | Filtro área/salário; cache de análise e expiração |
| Persistência | `src/historico.py`, `src/persistencia.py` | PostgreSQL (Neon, pooler); lease em tabela; limites por transação |
| Operação | `keep_alive.py`, `src/saude.py`, `src/logger.py` | `/health`, sanitização de segredos |
| Testes | `tests/` (30 arquivos) | Isolamento forte: sem `.env`, sem rede externa, Gemini bloqueado |

Pontos fortes confirmados na leitura do código: gravação como `pendente` **antes** do envio
(nenhuma vaga se perde), trava entre instâncias compatível com PgBouncer, prazos em todas as
chamadas externas, PDF isolado em processo sem os segredos no ambiente, sanitização de token/chave/senha
em logs e alertas, TLS nunca desativado, queries parametrizadas.

---

## 4. Testes executados

| Ambiente | Comando | Total | ✅ | ❌ | ⏸ | Duração |
|---|---|---|---|---|---|---|
| Windows + SQLite | `python self_check.py` | 391 | 328 | 0 | 63 | 141 s |
| Windows + PostgreSQL 18 via PgBouncer | `TEST_DATABASE_URL=... python -m unittest discover -s tests -t . -b` | 391 | 390 | 0 | 1 | 212 s |
| Linux (python:3.13-slim, Python 3.13.18) + SQLite | idem, num container com cópia do projeto sem `.env` | 391 | 329 | 0 | 62 | 110 s |
| Linux + PostgreSQL 18 via PgBouncer | idem | 391 | 391 | 0 | 0 | 161 s |

- Pulados no Windows + PostgreSQL: 1 teste que lê `/proc/<pid>/environ` (só existe no Linux); no Linux
  ele rodou e passou. Pulados com SQLite: os testes que exigem PostgreSQL (`precisa_postgres`).
- **Taxa de aprovação entre os executados: 100% nos 4 ambientes; nenhuma falha ou erro.**
- Aviso na rodada Windows + PostgreSQL: 3 `ResourceWarning` de sockets locais de teste não fechados
  (portas efêmeras em `127.0.0.1`, não do banco). Higiene da suíte, sem efeito no resultado.
- Cobertura de código não foi medida (a ferramenta não está no projeto; não instalei para não mexer
  nas dependências).

Verificações adicionais executadas nesta análise (fora da suíte):

| ID | Verificação | Resultado | Evidência |
|---|---|---|---|
| CT-QA01 | `print` com emoji com a saída redirecionada no Windows | ❌ `UnicodeEncodeError` (cp1252) | `python -c "print('📝 ...')" \| cat` → exit 1 |
| CT-QA02 | Mensagem **editada** chega ao handler de botões | ❌ aceita com `update.message = None` | `MessageHandler(filters.TEXT & ~filters.COMMAND).check_update(edited)` → `True` |
| CT-QA03 | Segredos no README e no PDF publicados no GitHub | ✅ só exemplos | varredura por token Telegram, chave Google, URL com senha, host Neon, chat id |
| CT-QA04 | `.env` fora do git, TLS sempre verificado, segredos fora do código | ✅ | `self_check.py` (diagnóstico) |

---

## 5. Achados

Gravidade: **Alta** (operação ou segurança) · **Média** (prejudica sem derrubar) · **Baixa**.

### A1 — Alta — O GitHub e a máquina local divergiram; não se sabe qual código roda em produção
- **Evidência:** `origin/main` tem 2 commits feitos direto no GitHub (`27a91b7` em 11/12, README novo;
  `828b4ba` em 14/12, PDF, com `[skip render]`) sobre `e51af6d` (30/12/2025). O `main` local tem 14
  commits que nunca subiram (fases 2.9 a 3.5.1) e o `README.md` modificado, sem commit.
- **Impacto:** se o serviço do Render estiver ativo com deploy automático da `main`, a produção roda o
  código de dez/2025 — sem `/health`, sem estados de entrega, sem trava, sem cache e sem expiração. O
  commit de 11/12 não tem `[skip render]`, então pode ter disparado um deploy desse código antigo.
  Além disso, um `git push` do local será recusado (histórico divergente) e os dois README conflitam.
- **[VERIFICAR]** no painel do Render: status do serviço (ativo/suspenso), último deploy e commit.
- **Correção:** decidir qual README fica, integrar `origin/main` ao local (rebase ou merge), revisar e só
  então fazer push e deploy, com aprovação explícita.

### A2 — Média — Dependências com vulnerabilidades conhecidas
| Pacote | Versão | Vulnerabilidades | Corrigido em | Exposição no bot |
|---|---|---|---|---|
| pillow | 12.3.0 | até 42 | 13.0.0 (major) | Indireta: usado pelo pdfplumber ao ler PDFs da internet |
| cryptography | 46.0.7 | 4 (incl. OpenSSL embutido) | 48.0.1 / 49 / 50 (major) | Baixa: as falhas são em X.509/PKCS7, que o bot não usa |
| soupsieve | 2.10 | 3 | 3.0.2 / 4.0.0 (major) | Muito baixa: só afeta seletores CSS; o bot usa `find_all` |
| pdfminer.six | 20251107 | 1 (CVE-2025-70559, `pickle` em CMap) | 20251230 | Baixa: exige escrita local; fixado pelo pdfplumber 0.11.8 (atualizar para ≥ 0.11.9) |

- **Mitigação existente:** o PDF é lido num processo separado, com ambiente mínimo (sem token, chave ou
  banco) e limite de 120 s.
- **Correção:** fase própria de atualização (pdfplumber → 0.11.11, pillow 13, cryptography ≥ 48.0.1,
  soupsieve ≥ 3.0.2), com a suíte completa em Windows e Linux. Eram as atualizações adiadas na fase 2.9.4.

### A3 — Média — No Windows, com a saída redirecionada, todo log quebra
- **Evidência:** CT-QA01. `src/logger.py:62` faz `print` com emoji **fora** de `try` e **antes** de gravar
  no arquivo. Com a saída redirecionada (Agendador de Tarefas, serviço, `> arquivo`), o Python 3.13 usa
  cp1252 e lança `UnicodeEncodeError`: a linha de log se perde e o erro sobe para quem chamou (a
  varredura para no primeiro log). Os testes não pegam porque o `-b` troca a saída por um buffer.
- **Não afeta** o Render (Linux, UTF-8) nem a execução num terminal interativo.
- **Correção (engenheiro-revisor):** `sys.stdout.reconfigure(errors="backslashreplace")` na
  inicialização, ou gravar o arquivo antes e proteger o `print`; alternativa operacional: `PYTHONUTF8=1`.

### A4 — Média — **[HIPÓTESE]** A expiração depende do ano que a IA deduz
- **Evidência:** o prompt pede "Procure formato DD/MM" (`src/inteligencia.py:249`), mas exige a saída
  `dd/mm/aaaa`: o ano é inferido pelo modelo. Já houve uma data errada nos dados reais do Neon (prova em
  01/2026 com inscrições em 11/2026, pega pela checagem "prova antes do início").
- **Impacto:** se o modelo errar o ano de **todas** as datas da mesma forma, a checagem de coerência não
  pega: a oportunidade vira `expirado` e nunca é enviada, só com registro no log (sem alerta).
- **O que confirmaria:** comparar as datas extraídas com editais reais (o teste A/B pendente).
- **Mitigação sugerida:** só expirar quando a prova **e** o fim das inscrições forem passados, ou avisar
  no Telegram um resumo das vagas expiradas.

### A5 — Média — Não há CI
- Nenhum pipeline no repositório (`.github/` ausente). Os 391 testes só rodam manualmente.
- **Correção:** GitHub Actions mínimo: suíte em SQLite, suíte com serviço PostgreSQL 18 e `pip-audit`,
  bloqueando o merge em falha.

### A6 — Baixa — O PDF escolhido é sempre o primeiro `.pdf` da página
- `src/scraper.py:273`: `eh_pdf or (parece_edital and eh_pdf)` equivale a `eh_pdf`; o teste de "edital"
  não tem efeito. Um PDF de gabarito ou de outro concurso pode ser analisado no lugar do edital (o que
  reforça o risco A4).

### A7 — Baixa — As palavras-chave do PCI não filtram nada além de "RJ"
- `src/scraper.py:85-86` exige "rj" ou "rio de janeiro" no texto, e `PALAVRAS_CHAVE` contém "RJ" e
  "Rio de Janeiro": a condição é sempre verdadeira. "Informática", "TI", "Fiscal" etc. não têm efeito. O
  comportamento real é "qualquer link que cite RJ", menos `IGNORAR` (coerente com a coleta ampla planejada,
  mas a configuração engana).

### A8 — Baixa — Entradas do painel do Telegram
- Mensagem editada gera `AttributeError` (CT-QA02, `main.py:112`); responder a uma mensagem sem texto
  gera `TypeError` (`main.py:116`). Os dois só viram log CRITICO, sem outro efeito.
- Salário mínimo: "3500.50" vira R$ 350.050,00 (ponto tratado como milhar); "nan" e "inf" são aceitos
  (`main.py:118`). Só o dono usa e a resposta mostra o valor, mas um "nan" reprova toda vaga com
  salário identificado.

### A9 — Baixa — Outros pontos
- Horários em UTC no Render: "Última Busca" e o log usam o relógio do servidor (`main.py:311`,
  `src/logger.py:51`). **[VERIFICAR]** a variável `TZ` no Render.
- A trava usa o relógio da máquina, não o do banco (`src/historico.py:364`): um desvio de mais de 5 min
  entre instâncias permitiria tomar uma trava válida. Risco baixo com NTP.
- O botão "Inscrever-se" usa o link que a IA extraiu da página, validado só como http(s)
  (`src/notificador.py:143`): o conteúdo da página pode direcionar o botão para outro domínio.
- Servidor Flask de desenvolvimento escutando em `0.0.0.0` (`keep_alive.py:28`); localmente, o `/health`
  fica visível na rede local (não expõe segredos).
- `logs/bot_log.txt` sem rotação.
- Erro inesperado na varredura aparece como `concluida` no `/health` (`main.py:262`).
- Limpeza (ruff): imports sem uso (`ParseMode`, `KeyboardButton`), f-strings sem variável;
  `lista_admins`, `HORARIOS_HEARTBEAT` e o campo `fonte` não são usados; a Ajuda cita `/salario` e
  `/areas`, que não existem.
- Versão do Python não fixada no repositório (validado só em 3.13). O README manda definir
  `PYTHON_VERSION=3.13.14` no Render, o que cobre a produção se estiver configurado.
- Não há `.env.example` versionado; o bloco de exemplo e a tabela de variáveis do README fazem esse
  papel (as 4 obrigatórias são validadas na inicialização, sem expor valores).

---

## 5.1 Deploy no Render: checklist e rollback

**Antes do deploy**
1. Resolver A1: integrar `origin/main` ao local, decidir o README, revisar e fazer push (com aprovação).
2. Suíte verde em Windows e Linux, com SQLite e com PostgreSQL via PgBouncer (seção 4).
3. Conferir no Render: `TELEGRAM_TOKEN`, `CHAT_ID`, `DATABASE_URL`, `GEMINI_API_KEY`,
   `PYTHON_VERSION=3.13.14` e health check em `/health`.
4. Conferir (somente leitura) que as 4 tabelas de `migrar_estrutura()` existem no Neon (aplicada em
   28/11/2026); sem elas o bot funciona, mas sem cache e sem expiração antes dos filtros.
5. Backup: ponto de restauração do Neon antes do deploy.
6. Parar qualquer execução local do bot (duas instâncias = `Conflict` no polling do Telegram).

**Depois do deploy (smoke test)**
1. `/health` responde `200` com `"estado": "saudavel"` (o `503 iniciando` dos primeiros segundos é normal).
2. Log com "Banco de Dados (Neon) conectado", "Bot do Telegram inicializado" e a primeira varredura
   ~30 s depois, terminando com "Varredura finalizada" e a trava liberada.
3. No Telegram: ⚙️ Ver Status responde (comandos reais ainda não foram exercitados).
4. Erros `Conflict` só durante a troca de instâncias (1 a 2 min).

**Rollback**
- Código: "Rollback" para o deploy anterior no painel do Render.
- Banco: nada a desfazer. As migrações são só aditivas (`ADD COLUMN IF NOT EXISTS`,
  `CREATE TABLE IF NOT EXISTS`) e o código antigo continua lendo e gravando o histórico depois delas.

**Monitoramento proporcional**
- Health check do Render em `/health` (reinicia a instância travada).
- Sugestão sem custo: um monitor externo de disponibilidade batendo em `/health`, com aviso por
  e-mail/Telegram, porque no plano Free o serviço pode ser suspenso sem que ninguém perceba.
- Já existem: alerta no Telegram para vaga abandonada e logs CRITICO para banco, IA e Telegram fora.

---

## 6. Segurança

- ✅ Autorização: todos os handlers que mudam estado conferem o chat do dono.
- ✅ Segredos: sanitização em log, banco e alertas; `.env` ignorado; nada sensível nos arquivos públicos.
- ✅ SQL parametrizado; `SET LOCAL` com constantes do código.
- ⚠️ Dependências (A2) e link do botão vindo da IA (A9).
- ℹ️ O bot segue links encontrados nas páginas coletadas (SSRF teórico); no Render o impacto é baixo.

## 7. Performance

Não foram feitos testes de carga (um único usuário, até 5 vagas por ciclo de 4 h). Os limites de
tempo cobrem todas as etapas externas; o pior caso de uma vaga (~13 min) fica abaixo do limite de
"sem progresso" do `/health` (20 min).

## 8. Não executado

| Item | Motivo |
|---|---|
| Execução real (Telegram, Gemini, Neon, sites) e `dry_run.py` | Acessam produção; exigem autorização |
| Verificação do Render | Sem acesso ao painel/API nesta máquina |
| Comandos reais pelo Telegram | Exigem uma pessoa no chat |
| Teste A/B das datas e do filtro de área com editais reais | Exige chamadas reais ao Gemini |

## 9. Próximos passos sugeridos

| Prioridade | Ação | Responsável |
|---|---|---|
| P0 | Conferir o Render (A1) e decidir como integrar `origin/main` ao local | Usuário |
| P1 | Atualizar dependências vulneráveis (A2) numa fase própria | `engenheiro-revisor` + `qa-devops` |
| P1 | Corrigir a saída no Windows (A3) | `engenheiro-revisor` |
| P1 | Teste A/B de datas e áreas com editais reais (A4) | `qa-devops`, com autorização para o Gemini real |
| P2 | CI mínimo no GitHub Actions (A5) | `qa-devops` |
| P3 | A6–A9 | `engenheiro-revisor` |

## 10. Arquivos

- Criado: `docs/qa/relatorio-main-2026-12-18.md` (este relatório). Nenhum outro arquivo do projeto foi
  alterado. Nada foi commitado.
