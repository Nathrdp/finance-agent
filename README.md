# 💰 Finance Agent

Agente financeiro pessoal que funciona **pelo WhatsApp**. Você manda mensagens
em linguagem natural ("gastei 35 no almoço", "qual meu saldo?") e o agente
registra gastos, controla orçamentos, acompanha cartões e envia lembretes de
contas a vencer.

## ✨ Como funciona

```
WhatsApp ──> Twilio ──> /webhook (FastAPI) ──> responde 200 na hora
                              │
                              └──(background)──> Groq/Llama (interpreta) ──> Supabase
                                                       │
                                                       └──> resposta em pt-BR (envio ativo via Twilio REST)
```

O webhook responde ao Twilio imediatamente e processa a mensagem em background,
enviando a resposta via API REST do Twilio. Isso evita o timeout de 15s do Twilio.

- **Backend:** FastAPI + Uvicorn
- **IA:** Groq SDK (`llama-3.3-70b-versatile`)
- **WhatsApp:** Twilio (webhook de entrada + envio ativo via REST API)
- **Banco:** Supabase (cliente async)
- **Deploy:** Railway (Procfile + Cron Job)

## 💬 Exemplos de mensagens que o agente entende

| Você manda | O agente faz |
|---|---|
| `gastei 35 no almoço` | Registra R$ 35,00 em alimentação |
| `paguei 120 de uber esse mês` | Registra em transporte |
| `comprei uma camiseta de 80 no nubank` | Registra em compras, no cartão Nubank |
| `meu salário é 4500` | Atualiza o salário |
| `tenho faculdade de 890 que vence dia 10` | Cadastra conta fixa |
| `quero gastar no máximo 600 com alimentação` | Cria orçamento da categoria |
| `cadastra meu cartão inter, limite 3000, fecha dia 5` | Cadastra cartão de crédito |
| `quanto gastei esse mês?` | Resumo mensal por categoria |
| `qual meu saldo?` | Salário − contas fixas − gastos |
| `quanto já usei do nubank?` | Gastos no cartão + % do limite |

## 🧮 Categorias de gasto

`alimentação`, `transporte`, `saúde`, `lazer`, `moradia`, `educação`, `compras`, `outros`

## 🚨 Alertas automáticos

- **Orçamento:** ao registrar um gasto, se a categoria chegar a **80%** (ou
  estourar) o limite, um aviso é embutido na resposta.
- **Cartão:** ao registrar um gasto no crédito, se o cartão passar de **80%**
  do limite, um aviso é embutido na resposta.
- **Contas a vencer:** um cron diário chama `POST /run-alerts` e envia lembretes
  ativos para contas que vencem nos próximos 3 dias.

---

## ⚙️ Setup

### 1. Supabase

1. Crie um projeto em [supabase.com](https://supabase.com).
2. No painel, vá em **SQL Editor** e rode o conteúdo de
   [`migrations/001_schema.sql`](migrations/001_schema.sql).
3. Em **Project Settings → API**, copie:
   - `Project URL` → `SUPABASE_URL`
   - `service_role` (ou `anon`, conforme suas políticas) → `SUPABASE_KEY`

> ⚠️ Em produção, configure Row Level Security conforme sua necessidade. A
> `service_role` ignora RLS — use-a apenas no backend.

### 2. Twilio Sandbox (WhatsApp)

1. Crie uma conta em [twilio.com](https://www.twilio.com).
2. Vá em **Messaging → Try it out → Send a WhatsApp message**.
3. Conecte seu celular ao **Sandbox**: envie a mensagem `join <palavra>`
   (mostrada na tela) para o número do sandbox.
4. Em **Sandbox settings**, no campo **"When a message comes in"**, coloque a
   URL pública do seu webhook: `https://SEU_DOMINIO/webhook` (método `POST`).
5. Copie de **Account → API keys & tokens**:
   - `Account SID` → `TWILIO_ACCOUNT_SID`
   - `Auth Token` → `TWILIO_AUTH_TOKEN`
   - O número do sandbox → `TWILIO_WHATSAPP_FROM` (ex.: `whatsapp:+14155238886`)

### 3. Groq (IA)

1. Crie uma conta em [console.groq.com](https://console.groq.com).
2. Em **API Keys**, gere uma chave e copie para `GROQ_API_KEY` (formato `gsk_...`).

### 4. Variáveis de ambiente

Copie `.env.example` para `.env` e preencha:

```bash
cp .env.example .env
```

```
GROQ_API_KEY=gsk_...
SUPABASE_URL=https://xxxx.supabase.co
SUPABASE_KEY=eyJ...
TWILIO_ACCOUNT_SID=ACxxxx
TWILIO_AUTH_TOKEN=xxxx
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
```

> O `.env` é carregado automaticamente na inicialização (via `python-dotenv`).

---

## 🖥️ Rodando localmente

```bash
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# carregue as variáveis do .env (Linux/Mac):
export $(grep -v '^#' .env | xargs)

uvicorn app.main:app --reload --port 8000
```

Exponha o webhook para a internet com **localtunnel** (ou ngrok):

```bash
npx localtunnel --port 8000
# copie a URL https://... e cole no campo "When a message comes in" do Twilio
# adicionando /webhook ao final
```

Teste o healthcheck:

```bash
curl http://localhost:8000/health
# {"status":"ok"}
```

Agora mande uma mensagem no WhatsApp para o número do sandbox. 🎉

---

## 🚀 Deploy no Railway

1. Crie um projeto em [railway.app](https://railway.app) e conecte o repositório.
2. O Railway detecta o [`Procfile`](Procfile) automaticamente:
   ```
   web: uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
3. Em **Variables**, adicione todas as variáveis do `.env`.
4. Após o deploy, copie a URL pública do serviço (ex.: `https://finance-agent.up.railway.app`).
5. No Twilio Sandbox, aponte **"When a message comes in"** para
   `https://finance-agent.up.railway.app/webhook`.

### Cron Job de alertas (Railway)

Configure um **Cron Job** no Railway para chamar `POST /run-alerts` todo dia às 8h:

1. No projeto, adicione um novo serviço do tipo **Cron**.
2. Defina o agendamento (cron do Railway usa UTC — para 8h de Brasília use `0 11 * * *`):
   ```
   0 11 * * *
   ```
3. Comando do cron (faz uma requisição HTTP para o serviço web):
   ```bash
   curl -X POST https://finance-agent.up.railway.app/run-alerts
   ```

> Alternativa: qualquer agendador externo (cron-job.org, GitHub Actions, etc.)
> que faça um `POST` diário em `/run-alerts`.

---

## 📡 Endpoints

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/webhook` | Recebe mensagens do Twilio, responde 200 na hora e processa em background |
| `POST` | `/run-alerts` | Dispara lembretes de contas a vencer (cron) |
| `GET` | `/health` | Healthcheck |

---

## 🗂️ Estrutura

```
finance-agent/
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI + endpoints
│   ├── agent.py         # Interpretação com Groq/Llama e execução das intents
│   ├── database.py      # Camada Supabase (async)
│   └── alerts.py        # Envio ativo e alertas via Twilio REST
├── migrations/
│   └── 001_schema.sql   # Tabelas
├── requirements.txt
├── Procfile
├── .env.example
└── README.md
```
