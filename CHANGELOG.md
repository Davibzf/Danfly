# Changelog

## 1.0.0 (2026-12-05)

Primeira versão.

- Cliente para os cinco endpoints públicos: `/consulta`, `/danfe`, `/danfe/etiqueta`, `/danfe/simplificado` e `/danfe/etiqueta-html`.
- Uma exceção por família de `X-Error-Code`, com `codigo`, `mensagem`, `retry_after` e campos extras.
- Validação local da chave: formato `[A-Z0-9]{44}`, dígito verificador com CNPJ alfanumérico (NT 2026.004), modelo 55 e janela de datas no fuso de Brasília.
- Limitador local por grupo (60/min e 500/min), ajustado pelos cabeçalhos `RateLimit` e `X-RateLimit-*`.
- Repetição só do que vale repetir: `limite_minuto` após `Retry-After`, `503` com 1, 2, 4 e 8 s, falhas de rede. Cotas de 404 nunca são repetidas.
- Lote retomável com triagem prévia, proteção da cota de 404 do IP e do CNPJ e resumo em CSV.
- CLI `danfly` com `validar`, `consultar`, `danfe`, `etiqueta`, `simplificado`, `etiquetas`, `lote` e `limites`.
- Documentação de todos os limites, regras dos Termos de Uso e inconsistências da documentação da API.
