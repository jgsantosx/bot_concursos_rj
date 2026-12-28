<img src="assets/banner.svg" width="100%" alt="Bot de Concursos RJ: monitora concursos e vagas, lê o edital com IA e avisa no Telegram só o que vale a pena." />

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-FFD60A?style=for-the-badge&logo=python&logoColor=0A0A0A" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/Gemini-IA-0A0A0A?style=for-the-badge&logo=googlegemini&logoColor=FFD60A" alt="Gemini" />
  <img src="https://img.shields.io/badge/Telegram-Bot-0A0A0A?style=for-the-badge&logo=telegram&logoColor=FFD60A" alt="Telegram Bot" />
  <img src="https://img.shields.io/badge/PostgreSQL-Neon-0A0A0A?style=for-the-badge&logo=postgresql&logoColor=FFD60A" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/Deploy-Render-0A0A0A?style=for-the-badge&logo=render&logoColor=FFD60A" alt="Deploy no Render" />
</p>

Acompanhar concurso dá trabalho: tem que abrir site todo dia e ler edital inteiro só pra descobrir se a vaga é da sua área e se o salário compensa. Este bot faz isso por qualquer pessoa. Ela escolhe os **estados**, as **áreas**, a **escolaridade** e o **salário mínimo** no Telegram, e recebe só os concursos que combinam, com inscrição aberta e resumo feito pelo **Gemini**.

## Como funciona

```mermaid
flowchart LR
    A["PCI Concursos<br/>Concursos no Brasil"] --> B["Coleta só dos estados<br/>que alguém acompanha"]
    B --> C{"Inscrição<br/>aberta?"}
    C -- não --> X["Descarta"]
    C -- sim --> D{"Combina com<br/>alguém?"}
    D -- não --> W["Guarda sem<br/>gastar IA"]
    D -- sim --> E["Gemini lê o texto<br/>público da vaga"]
    E --> F[("PostgreSQL")]
    U["Preferências<br/>dos usuários"] --> F
    F --> G["Cada pessoa recebe<br/>as vagas dela"]
```

1. **Coleta:** a cada 4 horas, lê as páginas dos estados que alguém acompanha. O PCI Concursos é a fonte principal; do Concursos no Brasil entra só o que ainda não apareceu nele.
2. **Prazo:** concurso com inscrição encerrada não aparece. O prazo é conferido na coleta, depois da análise e de novo na hora de enviar. Se o concurso sai da lista do site, é encerrado.
3. **IA:** cada vaga é analisada **uma vez** e serve para todos. O Gemini extrai áreas, escolaridade, salário, datas, banca, benefícios e um resumo. Vaga que não combina com ninguém não gasta IA.
4. **Entrega:** o banco cruza vagas e preferências, e cada pessoa recebe cada alerta no máximo uma vez.
5. **Lembrete:** quem salva uma vaga com ⭐ é avisado 3 dias antes de a inscrição fechar. Se o prazo for prorrogado, o bot lembra de novo. Quem prefere menos mensagens troca os alertas por um resumo diário.

### Detalhes que fazem diferença

- **A IA não vê usuários:** o Gemini recebe só o texto público da vaga. O módulo de IA não acessa o banco, e um teste automatizado garante isso.
- **Sem enxurrada:** quem entra recebe uma lista curta das primeiras vagas já abertas, e o resto fica no botão **Ver vagas abertas**. Alerta automático é só para concurso novo.
- **Botão que responde na hora:** a tela muda com o que está na memória, e o banco é gravado em seguida. Várias pessoas são atendidas ao mesmo tempo, e os toques de cada uma seguem a ordem.
- **Concurso com cargos de tudo:** só as 3 áreas principais geram alerta. Pelas outras, a vaga aparece no fim da lista, marcada como "várias áreas".
- **IA instável?** Se o Gemini falhar, a vaga volta para a fila. Depois de 3 falhas, ela segue marcada para conferir o edital na mão. Se a cota estourar, a fila descansa 30 minutos.
- **Entrega confirmada:** a vaga só conta como enviada depois que o Telegram confirma. Quem bloqueia o bot deixa de receber até mandar `/start` de novo.
- **Poucos dados:** o bot guarda o id do Telegram, as escolhas e as vagas enviadas, salvas ou descartadas. Não guarda nome, telefone nem mensagens, e `/excluir_conta` apaga tudo.

### Limitações

- O PCI Concursos protege os editais em PDF com captcha e esconde os links para fora, e o bot não contorna isso. A análise usa o texto da notícia e, sem o site da banca, a vaga traz um botão que procura a inscrição no Google.
- O mesmo concurso pode aparecer duas vezes se os dois sites usarem nomes diferentes para o órgão.
- O resumo é feito por IA e pode errar. O edital oficial é sempre a referência.

## No Telegram

`/start` faz quatro perguntas (estados, áreas, escolaridade e salário) em uma mensagem só, que vai mudando a cada passo, e libera o painel:

| Botão | Comando | O que faz |
| --- | --- | --- |
| 🔎 Ver vagas abertas | `/vagas` | Lista 5 vagas por página, pelo prazo mais próximo. O número abre os detalhes |
| ⭐ Salvas | `/salvas` | Lista as vagas salvas que continuam abertas |
| 🔍 Buscar | `/buscar` | Procura em todos os concursos abertos já coletados. Qualquer texto enviado ao bot é uma busca |
| ⚙️ Meus filtros | `/filtros` | Mostra e muda estados, áreas, escolaridade, salário e alertas (na hora, resumo diário ou pausados) |
| ❓ Ajuda | `/ajuda` | Explica o funcionamento |

Cada vaga tem botões para salvar (⭐), compartilhar (📤) e tirar da lista (👎). O link compartilhado leva o amigo ao bot, já naquela vaga.

Cada filtro também tem o próprio comando: `/estados`, `/areas`, `/escolaridade`, `/salario 5000`, `/alertas` e `/pausar`.

Também existem `/privacidade` e `/excluir_conta`. O dono do bot (`CHAT_ID`) tem o `/admin`, com totais de usuários, vagas, entregas e erros de coleta.

## Stack

| Parte | Tecnologia |
| --- | --- |
| Linguagem | Python 3.13 |
| Bot e agendamento | python-telegram-bot (JobQueue) |
| Coleta | requests + BeautifulSoup, pdfplumber para PDFs com link direto |
| IA | Google Gemini (`google-genai`), resposta em JSON |
| Banco | PostgreSQL no Neon, via SQLAlchemy + psycopg2 |
| Hospedagem | Render, com keep-alive em Flask |

## Rodando na sua máquina

```bash
git clone https://github.com/jgsantosx/bot_concursos_rj.git
cd bot_concursos_rj
python -m venv .venv
source .venv/bin/activate      # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Crie um arquivo `.env` na raiz:

```env
# do @BotFather
TELEGRAM_TOKEN=token_do_seu_bot
# seu chat_id: dá acesso ao /admin
CHAT_ID=seu_chat_id
GEMINI_API_KEY=sua_chave_do_gemini
DATABASE_URL=postgresql://usuario:senha@host/banco
```

| Variável | Obrigatória | Para que serve |
| --- | --- | --- |
| `TELEGRAM_TOKEN` | Sim | Token do bot, do @BotFather |
| `CHAT_ID` | Sim | Chat do dono do bot: dá acesso ao `/admin`. `TELEGRAM_CHAT_ID` também é aceito |
| `GEMINI_API_KEY` | Sim | Chave da API do Google Gemini |
| `DATABASE_URL` | Sim | PostgreSQL (ex.: Neon) |
| `GEMINI_MODEL` | Não | Troca o modelo (veja os disponíveis com `python verificar_modelos.py`) |
| `ANALISES_POR_DIA` | Não | Teto diário de análises da IA (padrão: 300) |
| `PORT` e `RENDER_EXTERNAL_URL` | Não | O Render define as duas; o bot usa no keep-alive |

Se faltar uma obrigatória, o bot não sobe e diz qual falta.

E rode:

```bash
python main.py
```

O bot cria as tabelas sozinho. Em um banco que já existe, ele só acrescenta tabelas e colunas, sem apagar nada. Não rode duas cópias com o mesmo `TELEGRAM_TOKEN`: o Telegram aceita só uma.

### Testes

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Os testes sobem um PostgreSQL temporário com os programas instalados na máquina. Sem eles, defina `TEST_DATABASE_URL`: tudo acontece em um schema próprio, apagado no final. Nada acessa Telegram, Gemini, os sites ou o banco do `.env`.

### Ajustes

Em `config/settings.py` ficam os estados, as áreas, o intervalo entre coletas, o ritmo da IA, quantas vagas aparecem por página e o horário dos lembretes e do resumo.

## Deploy no Render

A cada `git push` na `main`, o Render instala as dependências e reinicia o bot. Configuração do serviço (web service):

| Item | Valor |
| --- | --- |
| Build command | `pip install -r requirements.txt` |
| Start command | `python main.py` |
| Health check path | `/` (o bot não tem `/health`) |
| Variáveis | As mesmas do `.env`, mais `PYTHON_VERSION=3.13.14` |
| Não definir | `PORT` e `RENDER_EXTERNAL_URL` (o Render cria as duas) |

`PYTHON_VERSION` precisa da versão completa. Sem ela, serviços novos usam o padrão do Render, uma versão em que o bot não foi validado.

Comportamentos do Render a conhecer (documentação do Render, consultada em 27/11/2026):

- **Health check:** `/` responde enquanto o servidor HTTP estiver de pé, mesmo que o bot do Telegram tenha parado.
- **Deploy sem downtime = duas cópias por um tempo.** A antiga continua rodando até a nova ficar no ar. Nesse intervalo (1 a 2 min) é normal ver erros `Conflict` do Telegram no log; a trava no banco impede coleta dupla.
- **Encerramento:** o Render manda SIGTERM e, 30 s depois, SIGKILL.
- **Plano Free:** o serviço é suspenso após 15 min sem tráfego de entrada (o bot faz auto-ping na própria URL a cada 10 min), e o Render pode reiniciar o serviço a qualquer momento.

## Estrutura

```text
bot_concursos_rj/
├── main.py                 # Comandos, botões e agendamento
├── keep_alive.py           # Servidor Flask mínimo para o Render não hibernar
├── verificar_modelos.py    # Lista os modelos do Gemini disponíveis para a sua chave
├── config/
│   └── settings.py         # Estados, áreas, ritmo e limites
├── src/
│   ├── varredura.py        # Trabalho de fundo: coleta, análise, alertas, lembretes e resumo
│   ├── scraper.py          # Coleta no PCI Concursos e leitura de páginas e PDFs
│   ├── scraper_extra.py    # Coleta no Concursos no Brasil, sem repetir o PCI
│   ├── inteligencia.py     # Prompt e chamada ao Gemini (sem acesso a usuários)
│   ├── banco.py            # Conexão, tabelas e trava entre cópias do bot
│   ├── oportunidades.py    # Vagas, análises, listas, busca, vagas salvas e entregas
│   ├── usuarios.py         # Cadastro e preferências no banco
│   ├── sessao.py           # Escolhas em memória, para o botão responder na hora
│   ├── notificador.py      # Cartão da vaga e envio
│   ├── menu.py             # Telas do painel: textos, botões e listas
│   ├── valores.py          # Leitura e formatação de valores em reais
│   └── logger.py           # Registro de logs
├── tests/                  # Testes automatizados (pytest)
├── assets/banner.svg
├── Documentacao_Bot_Concursos.pdf
├── requirements.txt
└── requirements-dev.txt    # requirements.txt + pytest
```

## Documentação

O [`Documentacao_Bot_Concursos.pdf`](Documentacao_Bot_Concursos.pdf) descreve a versão anterior, de um usuário só, e ainda não foi atualizado para o SaaS.

---

<p align="center">Feito por <a href="https://github.com/jgsantosx">João Gabriel</a>, no Rio de Janeiro. Se te ajudou a achar um concurso, deixa uma ⭐</p>
