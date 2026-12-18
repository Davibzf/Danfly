# Códigos de erro

A API responde erros em JSON e repete o código no cabeçalho `X-Error-Code`, que é o contrato estável:

```http
HTTP/1.1 400 Bad Request
X-Error-Code: dv_invalido
Content-Type: application/json

{"error": "dv_invalido", "message": "Digito verificador da chave invalido (mod-11)."}
```

No Danfly, cada código vira uma exceção. Todas herdam de `ConsultaDanfeError` e têm:

| Atributo | Conteúdo |
| --- | --- |
| `codigo` | O `X-Error-Code` (ou o código local equivalente) |
| `mensagem` | Texto para exibir; pode mudar entre versões da API |
| `status_http` | Status da resposta; `None` quando o erro foi detectado antes de enviar |
| `retry_after` | Segundos para esperar, quando a API informa |
| `extra` | Campos a mais do corpo (por exemplo `data_emissao` e `janela_atual`) |
| `local` | `True` quando o Danfly barrou a entrada sem chamar a API |

## Tabela completa

| HTTP | `codigo` | Exceção | Quando acontece | Repetir? |
| --- | --- | --- | --- | --- |
| 202 | `pendente` | `NotaPendente` | NF-e em contingência, ainda não autorizada | Mais tarde (horas) |
| 400 | `chave_obrigatoria` | `ErroValidacao` (`ChaveInvalidaLocal`) | Chave não enviada | Não |
| 400 | `chave_invalida` | `ErroValidacao` (`ChaveInvalidaLocal`) | Não tem 44 caracteres `[A-Z0-9]` | Não |
| 400 | `dv_invalido` | `ErroValidacao` (`ChaveInvalidaLocal`) | Dígito verificador errado | Não |
| 400 | `tipo_nao_suportado` | `ErroValidacao` (`ChaveInvalidaLocal`) | Chave de outro modelo que não 55 | Não; envie o XML |
| 400 | `data_fora_da_janela` | `ForaDaJanela` (`ForaDaJanelaLocal`) | Emissão fora do mês corrente/anterior | Não; envie o XML |
| 400 | `xml_obrigatorio` | `ErroValidacao` | Campo `xml` ausente (ou arquivo local inexistente) | Não |
| 400 | `xml_vazio` | `ErroValidacao` | Arquivo vazio | Não |
| 400 | `tipo_xml_invalido` | `ErroValidacao` | Tipo não identificado; informe `tipo` | Não |
| 400 | `opcoes_invalidas` | `ErroValidacao` | `opcoes` com JSON ou valores inválidos | Não |
| 400 | `upload_invalido` | `ErroValidacao` | Upload malformado | Não |
| 404 | `nao_encontrada` | `NaoEncontrada` | A SEFAZ não devolveu XML; **conta na cota de 404** | Não no mesmo dia |
| 413 | `arquivo_muito_grande` | `ArquivoMuitoGrande` | XML acima de 5 MB | Não |
| 413 | `limite_arquivos` | `ArquivoMuitoGrande` | Mais de 20 XMLs em `etiqueta-html` | Não; divida em lotes de 20 |
| 422 | `falha_geracao_pdf` | `FalhaGeracao` | O XML chegou, o PDF não saiu | Não; confira o XML |
| 422 | `xml_recovery_falhou` | `FalhaGeracao` | Não deu para recuperar a nota a partir do arquivo | Não |
| 422/500 | `pdf_corrompido` | `FalhaGeracao` | PDF gerado inválido | Não |
| 500 | `pdf_vazio` | `FalhaGeracao` | PDF gerado vazio | A documentação sugere tentar de novo após 1 a 2 min |
| 500 | `falha_geracao_html` | `FalhaGeracao` | Falha ao montar as etiquetas HTML | Com menos XMLs: a documentação sugere de 5 a 10 por requisição |
| 429 | `limite_minuto` | `LimitePorMinuto` | Passou de 60/min (consulta) ou 500/min (danfe) | **Sim, automático**, após `Retry-After` |
| 429 | `cota_404_ip` | `Cota404IP` | 500 respostas 404 no dia neste IP | Só depois da meia-noite de Brasília |
| 429 | `cota_404_cnpj` | `Cota404CNPJ` | 500 respostas 404 no dia para o emitente (só em `/consulta`) | Só depois de até 24 h; envie o XML em `/danfe` |
| 500 | `erro_interno` | `ErroInterno` | Erro inesperado no servidor | Mais tarde |
| 503 | `servico_indisponivel` | `ServicoIndisponivel` | SEFAZ ou serviço interno fora do ar | **Sim, automático**: 1 s, 2 s, 4 s, 8 s |
| 503 | `cota_serpro_servico` | `ServicoIndisponivel` | Teto diário do uso interno do aplicativo pago (não deveria aparecer na API pública) | Mais tarde; não é repetido automaticamente |

## Erros só do Danfly

| `codigo` | Exceção | Quando |
| --- | --- | --- |
| `api_key_obrigatoria` | `ErroValidacao` | `somente_cache=True` sem `api_key` |
| `erro_de_rede` | `ErroDeRede` | DNS, conexão ou tempo esgotado, depois das repetições |
| `resposta_invalida` | `RespostaInesperada` | A API respondeu algo que não é o PDF/JSON/HTML esperado |
| `resposta_muito_grande` | `RespostaInesperada` | A resposta passou de 32 MB (ajuste com `max_resposta_bytes`); o resto não é lido |
| `chave_divergente` | `RespostaInesperada` | `consultar()` recebeu documento ou XML de outra chave; nada é salvo e o lote marca `erro` |
| `xml_invalido` | `RespostaInesperada` | O XML devolvido por `consultar()` está malformado, não está em UTF-8 ou traz DTD/entidade |
| `http_<status>` | conforme o status | A API respondeu erro sem código nenhum |

Um código novo que a API venha a criar não quebra nada: ele cai na exceção do status HTTP (`400` → `ErroValidacao`, `5xx` → `ErroInterno`) com o `codigo` original preservado.

## Hierarquia

```
ConsultaDanfeError
├── ErroValidacao
│   ├── ChaveInvalidaLocal
│   ├── ForaDaJanela
│   │   └── ForaDaJanelaLocal
│   └── ArquivoMuitoGrande
├── NaoEncontrada
├── NotaPendente
├── LimiteExcedido
│   ├── LimitePorMinuto
│   ├── Cota404IP
│   └── Cota404CNPJ
├── FalhaGeracao
├── ServicoIndisponivel
├── ErroInterno
├── ErroDeRede
└── RespostaInesperada
```

## Na linha de comando

| Saída | Significado |
| --- | --- |
| `0` | Deu certo |
| `1` | A API recusou ou falhou (`NaoEncontrada`, `NotaPendente`, `FalhaGeracao`, `ServicoIndisponivel`...) |
| `2` | Entrada inválida (`ErroValidacao`, arquivo inexistente, opção errada) |
| `3` | Limite ou cota atingido (`LimiteExcedido`), ou lote interrompido para proteger a cota |
| `130` | Interrompido com Ctrl+C (no lote, rode de novo para continuar) |
