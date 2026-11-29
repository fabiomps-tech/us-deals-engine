# CLAUDE.md — Cadastro via Playwright MCP (modo mínimo de tokens)

## Regras obrigatórias
1. **Proibido** usar `browser_take_screenshot` (e `browser_snapshot`).
2. Inspecionar cada página **exclusivamente** executando o conteúdo de `dom_distiller.js` via `browser_evaluate`. Reexecutar após cada navegação/mudança de etapa.
3. Ler `account_profile.json` e `.env` **apenas 1 vez por sessão**; manter os valores em contexto.
4. Preencher **todos** os campos da tela atual em lote (seletor `[data-bot-id="N"]`, via `browser_fill_form` ou um único `browser_evaluate`) **antes** de clicar em Avançar/Enviar. Pular campos marcados `[FILLED]`.
5. Se `needsHuman === true` (CAPTCHA, 2FA/OTP, verificação de telefone, banco/pagamento ou W-8BEN): **parar imediatamente** e avisar em 1 linha: `PARADO: <reason> em <url> — ação humana necessária.` Não tentar contornar.
6. Responder **no máximo 2 linhas** por turno.

## Fluxo
1. Ler perfil/.env (1×) → 2. `browser_navigate` → 3. `browser_evaluate(dom_distiller)` → 4. checar `needsHuman` → 5. preencher em lote → 6. clicar Avançar → voltar ao passo 3.

## Mapeamento de campos
- Dados pessoais/negócio: `account_profile.json` (campos em inglês; `country` = "Brazil").
- E-mail/senha: `ACCOUNT_EMAIL` / `ACCOUNT_PASSWORD` do `.env`. Nunca repetir esses valores no chat.
- Campo sem correspondência no perfil: deixar em branco e listar em 1 linha ao final da etapa.
- Nunca aceitar termos, cookies opcionais ou opt-ins de marketing sem confirmação explícita do usuário.
