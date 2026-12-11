# AI Time Tracker (by OrdepRoinuj)

Um app pequeno que fica na bandeja do Windows (perto do relógio) e mostra num painel só:

- **Claude**: limites de 5 horas e semanal do seu plano (os mesmos do Claude Desktop, da web e do Claude Code).
- **Antigravity IDE**: cota de cada grupo de modelos (Gemini; Claude e GPT), com os limites de 5h e semanal.
- **Gemini (app/web)**: limites de 5h e semanal, lidos por uma extensão do Chrome/Edge.
- **ChatGPT / Codex**: limites do plano (5h, semanal ou mensal, conforme o plano), lidos pelo login do Codex ou pela extensão.
- **Tempo de uso**: quanto tempo você passou em Claude, Gemini e Antigravity hoje e nos últimos 7 dias.
- **Recomendação**: onde usar Claude e Gemini agora, e quando o ChatGPT/Codex volta (ex.: "Antigravity zerado, use o Claude Desktop com 85% livre").
- **Avisos** do Windows quando um limite estiver acabando (20% e 5%, configurável) e quando ele voltar.

O ícone na bandeja é um anel que mostra quanto Claude você ainda tem disponível na melhor opção
(verde > 50%, amarelo até 50%, vermelho até 20%). Passe o mouse por cima para ver o resumo.

## Instalação

1. Instale o **Python 3.10 ou mais novo**: https://www.python.org/downloads/
   Na primeira tela do instalador, marque **"Add python.exe to PATH"**.
2. Extraia esta pasta para um lugar fixo, por exemplo `C:\Users\SeuNome\MonitorIA`.
3. Dê dois cliques em **`iniciar.bat`**.
   Na primeira vez ele instala o que precisa (leva cerca de 1 minuto). Depois disso, abre na hora.

## Configurar o Claude (uma vez só)

Clique em **⚙ Configurações** no painel e cole o cookie `sessionKey` do claude.ai:

1. Abra https://claude.ai no Chrome ou Edge, já logado.
2. Aperte **F12**, abra a aba **Application** (ou **Aplicativo**) → **Cookies** → `https://claude.ai`.
3. Encontre **`sessionKey`** (o valor começa com `sk-ant-sid…`), copie o valor e cole no campo.
4. Clique em **Salvar**.

O cookie fica só no seu PC, criptografado com a sua conta do Windows (DPAPI).
**Não compartilhe esse valor com ninguém:** ele dá acesso à sua conta do Claude.
Ele costuma valer por algumas semanas. Quando expirar, o painel avisa e é só colar um novo.

> Se você usa o **Claude Code** logado neste PC, dá para pular o cookie: o app usa o login do
> Claude Code automaticamente.

## Antigravity

Não precisa configurar nada. Com o Antigravity aberto, o app encontra o servidor local da IDE
(em 127.0.0.1) e lê a mesma cota que aparece em *Models & Usage*. Com o Antigravity fechado,
aparece "Antigravity não está aberto".

## ChatGPT / Codex

O app tenta duas fontes, nesta ordem:

1. **Login do Codex** neste PC (`%USERPROFILE%\.codex\auth.json`): não precisa configurar nada.
   Se o login expirar, abra o Codex uma vez que ele renova sozinho.
2. **Extensão do navegador** (a mesma do Gemini, veja abaixo): lê `chatgpt.com/settings/usage`.

Importante: segundo a própria página do ChatGPT, esse limite vale para **Codex, Work e agentes**.
**As conversas de chat comuns não entram nele.** No plano Free aparece um limite mensal.
Nos planos pagos aparecem as janelas de 5 horas e semanal.

## Gemini e ChatGPT (extensão do navegador)

O Gemini mostra os limites em **gemini.google.com/usage** e o ChatGPT em **chatgpt.com/settings/usage**.
Uma extensão pequena lê essas páginas no seu Chrome ou Edge e manda só as porcentagens para o
Monitor de IA, pelo endereço local 127.0.0.1. Os cookies da sua conta Google **nunca saem do navegador**.

> **Já tinha a extensão instalada?** Em `chrome://extensions`, clique no botão de recarregar (↻) dela.
> Ela passa a se chamar "AI Time Tracker - Gemini e ChatGPT".

### Instalar a extensão (uma vez só)

1. No Chrome, abra `chrome://extensions` (no Edge, `edge://extensions`).
2. Ative o **Modo do desenvolvedor** (canto superior direito no Chrome, menu lateral no Edge).
3. Clique em **Carregar sem compactação** e escolha a pasta **`extensao_gemini`**, que fica dentro da pasta do Monitor de IA.
4. Confira se você está logado no Gemini e no ChatGPT **nesse** navegador.
5. Clique no ícone da extensão (fixe-o no quebra-cabeça 🧩 da barra) e depois em **Ler agora**.

A cada 15 minutos (dá para mudar no popup da extensão) ela lê as páginas de Uso **em segundo plano,
sem abrir janelas**: a página é carregada num documento oculto da própria extensão. Ela também:

- pergunta ao AI Time Tracker o que precisa ser lido, então pula o ChatGPT quando ele já vem pelo login do Codex
  e pula as IAs que você desmarcou no painel;
- não lê nada se o AI Time Tracker estiver fechado.

Sempre que você mesmo abrir a página de Uso do Gemini ou do ChatGPT, ela também atualiza.

Se a leitura em segundo plano falhar, o popup avisa. Nesse caso você pode marcar
**"Se falhar em segundo plano, usar janela minimizada"** (desligado por padrão) ou abrir a página de Uso uma vez.

> Detalhe técnico: para carregar a página no documento oculto, a extensão remove os cabeçalhos que
> proíbem exibição em frame, **somente** nos frames abertos por ela mesma e só durante a leitura.
> Abas normais não são afetadas.

Para isso funcionar, o navegador precisa estar aberto. Se a leitura tiver mais de 1h30, o painel avisa que está desatualizada.


O card **Tempo de uso** conta os minutos em Claude, ChatGPT (app, site e Codex), Gemini e Antigravity pela janela ativa.
O tempo só é contado quando a janela está em primeiro plano e você mexeu no PC nos últimos 5 minutos.

## Uso no dia a dia

- O **X** da janela só esconde o painel; o app continua rodando na bandeja.
- Cada card tem uma **caixa de seleção** ao lado do nome. Desmarcada, o app para de consultar
  aquela IA, ela sai dos avisos, do ícone e da recomendação, e o tempo de uso dela deixa de ser contado.
  Marque de novo para voltar a acompanhar. A escolha fica salva.
- Clique no ícone da bandeja para abrir o painel. Com o botão direito você tem
  *Atualizar agora* e *Sair*.
- Em Configurações, marque **Iniciar junto com o Windows** para ele abrir sozinho ao ligar o PC.

## Se algo não aparecer

Clique em **Diagnóstico**. O app salva as respostas brutas (sem e-mail, nome nem tokens) em
`%APPDATA%\MonitorIA\diagnostico.json` e abre a pasta. O log fica em `%APPDATA%\MonitorIA\monitor.log`.

Problemas comuns:

| Mensagem | O que fazer |
|---|---|
| claude.ai recusou o cookie (401/403) | Cole um `sessionKey` novo. |
| Bloqueio do Cloudflare | Espere alguns minutos e clique em Atualizar. Se continuar, gere um cookie novo. |
| Antigravity aberto, mas o servidor local não respondeu | Feche e abra o Antigravity, depois clique em Atualizar. |
| Token do Claude Code expirou | Abra o Claude Code uma vez para renovar, ou use o cookie. |
| Login do Codex expirou | Abra o Codex uma vez. Enquanto isso, o app usa a extensão. |
| Gemini: Monitor de IA não está aberto no PC (no popup) | Abra o Monitor de IA e clique em Ler agora na extensão. |
| Gemini: Porta 47823 ocupada | Outro programa está usando essa porta; feche-o ou reinicie o PC. |

## Aviso importante

Nem a Anthropic nem o Google oferecem uma API oficial para consultar esses limites. O app usa os
mesmos endpoints internos que as próprias páginas de uso usam, então **pode parar de funcionar
quando eles mudarem algo**. Nesse caso, o Diagnóstico ajuda a ajustar o código.

O app só **lê** dados: ele não envia mensagens, não gasta sua cota e não manda nada para
servidores de terceiros.

## Arquivos

- `monitor_ia.py`: painel e ícone da bandeja
- `nucleo.py`: coleta dos dados, alertas e rastreio de tempo
- `iniciar.bat`: instala as dependências e abre o app
- `recursos/`: logo e ícones do app
- `extensao_gemini/`: extensão do Chrome/Edge que lê os limites do Gemini e do ChatGPT
- `%APPDATA%\MonitorIA\`: configuração, histórico de tempo de uso e log
