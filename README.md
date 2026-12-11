<img src="assets/banner.svg" width="100%" alt="Bot de Concursos RJ: monitora concursos e vagas, lê o edital com IA e avisa no Telegram só o que vale a pena." />

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-FFD60A?style=for-the-badge&logo=python&logoColor=0A0A0A" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/Gemini-IA-0A0A0A?style=for-the-badge&logo=googlegemini&logoColor=FFD60A" alt="Gemini" />
  <img src="https://img.shields.io/badge/Telegram-Bot-0A0A0A?style=for-the-badge&logo=telegram&logoColor=FFD60A" alt="Telegram Bot" />
  <img src="https://img.shields.io/badge/PostgreSQL-Neon-0A0A0A?style=for-the-badge&logo=postgresql&logoColor=FFD60A" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/Deploy-Render-0A0A0A?style=for-the-badge&logo=render&logoColor=FFD60A" alt="Deploy no Render" />
</p>

Acompanhar concurso dá trabalho: tem que abrir site todo dia e ler edital inteiro só pra descobrir se a vaga é da sua área e se o salário compensa. Este bot faz isso sozinho. Ele varre os sites de concursos, lê a página e o edital em PDF, usa o **Gemini** pra extrair o que importa e manda no **Telegram** só as vagas que passam nos seus filtros.

## Como funciona

```mermaid
flowchart LR
    A["PCI Concursos"] --> B["Filtro por<br/>palavras-chave"]
    A2["Concursos no Brasil<br/>(lista do RJ)"] --> C
    B --> C{"Já vi<br/>esse link?"}
    C -- sim --> X["Ignora"]
    C -- não --> D["Lê a página<br/>e o edital em PDF"]
    D --> E["Gemini extrai cargo,<br/>salário, datas e banca"]
    E --> F{"Área e salário<br/>batem?"}
    F -- sim --> G["Alerta no Telegram"]
    F -- não --> H["Descarta"]
    G --> I[("Histórico<br/>PostgreSQL")]
    H --> I
```

1. **Coleta:** a cada 4 horas, busca publicações novas em duas fontes. No PCI Concursos (Sudeste), fica só com os títulos que têm palavras-chave como Rio de Janeiro, TI, Sistemas e Fiscal, e descarta termos como Estagiário e Professor. No Concursos no Brasil, pega a lista de concursos do RJ.
2. **Memória:** cada link já analisado fica numa tabela do PostgreSQL. Uma vaga nunca é analisada nem notificada duas vezes, mesmo se o serviço reiniciar.
3. **Leitura:** abre a página da vaga e, se houver edital em PDF, lê até 12 páginas dele direto da memória.
4. **IA:** o Gemini responde em JSON com cargo, salário, início e fim das inscrições, data da prova, banca, benefícios, link de inscrição e um resumo.
5. **Filtro:** a vaga só é enviada se for da área desejada e o salário for maior ou igual ao mínimo configurado. Vagas sem salário identificado passam, por segurança.
6. **Alerta:** a mensagem chega formatada no Telegram, com botão direto para a inscrição na banca (ou para o edital, se a IA não achar o link).

### Detalhes que fazem diferença

- **IA instável?** Se o Gemini falhar ou a cota estourar (erro 429), o bot tenta de novo até 3 vezes. Se mesmo assim não der, a vaga chega no Telegram marcada para conferir o edital na mão, em vez de sumir.
- **Sem pressa:** analisa até 5 vagas novas por ciclo, com uma pausa entre cada uma, pra respeitar o limite gratuito da API.
- **Painel só do dono:** o menu e os botões só respondem ao chat configurado em `CHAT_ID`.
- **Não dorme no Render:** um servidor Flask mínimo responde na porta do serviço e um auto-ping a cada 10 minutos evita a hibernação do plano gratuito.

## No Telegram

Exemplo de alerta (os dados abaixo são ilustrativos):

```text
🎯 NOVA OPORTUNIDADE ENCONTRADA!

📚 Concurso Exemplo - Analista de TI
🏛️ Banca: Fundação Exemplo

💰 Salário Base: R$ 6.500,00

🗓️ Cronograma:
🟢 Início: 05/01/2027
🔴 Fim: 30/01/2027
📝 Prova: 15/03/2027

🎁 Benefícios & Auxílios:
VA + plano de saúde

🧠 Resumo Rápido:
Vaga de TI no RJ, nível superior, inscrições abertas.

[ 📝 Inscrever-se na Banca ]
[ 🔙 Abrir Painel de Controle ]
```

O painel de controle fica no teclado do próprio Telegram:

| Botão | O que faz |
| --- | --- |
| 🔎 Buscar Agora | Roda uma varredura na hora, sem esperar o próximo ciclo |
| ⚙️ Ver Status | Mostra se está ativo, a última busca, o salário mínimo e as áreas |
| ⏯️ Pausar/Retomar | Liga e desliga as varreduras automáticas |
| 💰 Mudar Salário | Pergunta o novo salário mínimo |
| 🎯 Mudar Áreas | Pergunta as áreas de interesse, separadas por vírgula |
| ❓ Ajuda | Mostra a ajuda rápida |

Comandos: `/start` e `/menu` abrem o painel, e `/limpar_areas` remove o filtro de áreas.

## Stack

| Parte | Tecnologia |
| --- | --- |
| Linguagem | Python 3.13 |
| Bot e agendamento | python-telegram-bot (JobQueue) |
| Coleta | requests + BeautifulSoup, pdfplumber para os editais |
| IA | Google Gemini (`google-generativeai`), resposta em JSON |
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
TELEGRAM_TOKEN=token_do_seu_bot          # do @BotFather
CHAT_ID=seu_chat_id                      # o bot só responde a esse chat
GEMINI_API_KEY=sua_chave_do_gemini
DATABASE_URL=postgresql://usuario:senha@host/banco
```

E rode:

```bash
python main.py
```

O bot cria a tabela do histórico sozinho na primeira execução. Para ver quais modelos do Gemini a sua chave pode usar, rode `python verificar_modelos.py`.

### Ajustando os filtros

Em `config/settings.py`:

| Configuração | Padrão | Para quê |
| --- | --- | --- |
| `PALAVRAS_CHAVE` | Rio de Janeiro, RJ, TI, Sistemas, Fiscal... | Termos que um título precisa ter para ser analisado |
| `IGNORAR` | Estagiário, Fundamental, Professor | Termos que descartam o título na hora |
| `INTERVALO_HORAS` | 4 | De quanto em quanto tempo roda a varredura |
| `SALARIO_MINIMO` | 3000.00 | Salário mínimo inicial (dá pra mudar pelo Telegram) |

## Deploy no Render

O serviço roda no Render com deploy automático: a cada `git push` na `main`, o Render instala as dependências e reinicia o bot. Configure as mesmas variáveis do `.env` no painel do Render. As variáveis `PORT` e `RENDER_EXTERNAL_URL` o próprio Render define, e o bot usa as duas para o keep-alive.

## Estrutura

```text
bot_concursos_rj/
├── main.py                 # Bot do Telegram, agendamento e ciclo de varredura
├── keep_alive.py           # Servidor Flask mínimo para o Render não hibernar
├── verificar_modelos.py    # Lista os modelos do Gemini disponíveis para a sua chave
├── config/
│   └── settings.py         # Palavras-chave, intervalo e salário mínimo
├── src/
│   ├── scraper.py          # Coleta no PCI Concursos e leitura de páginas e PDFs
│   ├── scraper_extra.py    # Coleta no Concursos no Brasil (RJ)
│   ├── inteligencia.py     # Prompt e chamada ao Gemini, resposta em JSON
│   ├── historico.py        # Links já analisados, no PostgreSQL
│   ├── notificador.py      # Mensagem formatada e botões no Telegram
│   ├── menu.py             # Teclado e textos do painel de controle
│   └── logger.py           # Registro de logs
├── assets/banner.svg
├── Documentacao_Bot_Concursos.pdf
└── requirements.txt
```

## Documentação

A documentação técnica completa está em [`Documentacao_Bot_Concursos.pdf`](Documentacao_Bot_Concursos.pdf).

---

<p align="center">Feito por <a href="https://github.com/jgsantosx">João Gabriel</a>, no Rio de Janeiro. Se te ajudou a achar um concurso, deixa uma ⭐</p>
