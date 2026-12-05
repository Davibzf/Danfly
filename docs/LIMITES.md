# Limites e regras da API pública do Consulta DANFE

Tudo o que a API pública impõe, conferido na [documentação oficial](https://consultadanfe.com/api) e nos [Termos de Uso](https://consultadanfe.com/termos) (atualizados em 1º de janeiro de 2026) e testado contra a API em **dezembro de 2026**. Os Termos avisam que os limites **podem mudar sem aviso prévio**; por isso o Danfly também lê os cabeçalhos de cada resposta e se ajusta ao que o servidor informar.

O que o Danfly faz com cada regra está na coluna da direita.

## 1. Limites de requisições

| Limite | Valor | Escopo | O que o Danfly faz |
| --- | --- | --- | --- |
| `POST /api/v1/consulta` | **60 por minuto** | por IP | Limitador local (janela deslizante de 60 s) segura a 61ª requisição até abrir vaga |
| `POST /api/v1/danfe`, `/danfe/etiqueta`, `/danfe/simplificado`, `/danfe/etiqueta-html` | **500 por minuto** | por IP | Mesmo limitador, num grupo separado |
| Respostas **404** (`nao_encontrada`) | **500 por dia** | por IP; libera à **meia-noite de Brasília** | No lote, para em 450 404 (`--max-404`); ao receber `cota_404_ip`, encerra o lote |
| Respostas **404** do mesmo emitente | **500 por dia** | por **CNPJ emitente**, de **qualquer IP**; bloqueio de até 24 h | No lote, ao receber `cota_404_cnpj`, pula as demais chaves daquele CNPJ |
| Mesma chave, mesmo IP | conta **uma vez** | janela de 5 minutos | Nada a fazer: repetir a mesma chave logo em seguida não gasta cota |
| Erros de validação (`400`) | contam no limite **por minuto** | por IP | Validação local da chave antes de enviar (veja a seção 2) |

Testado em dezembro de 2026: duas chamadas com erro de validação seguidas levaram o `remaining` de 59 para 58. Elas não entram na cota de 404, mas gastam o limite por minuto.

Com uma `X-Api-Key` (chaves legadas, ver seção 5) não há limite; o Danfly então desliga o limitador local.

### Cabeçalhos de limite

Toda resposta traz os dois formatos:

```http
RateLimit: limit=60, remaining=59, reset=60
RateLimit-Policy: 60;w=60
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 59
X-RateLimit-Reset: 1796443260
```

| Cabeçalho | Unidade |
| --- | --- |
| `RateLimit` (`reset=`) | segundos até a janela reiniciar (IETF draft) |
| `X-RateLimit-Reset` | horário Unix (epoch) |
| `Retry-After` | segundos; vem nas respostas `429` e em alguns `503` |

O Danfly lê os dois formatos (`InfoLimite.dos_cabecalhos`), expõe o último valor em `cliente.ultimo_limite` e em `Documento.limite`, reduz o limite local se o servidor anunciar um menor e espera o `reset` quando `remaining` chega a 0.

### Resposta 429

```json
{
  "error": "rate_limit_exceeded",
  "error_code": "limite_minuto",
  "message": "...",
  "retry_after": 42
}
```

`error_code` (e o cabeçalho `X-Error-Code`) diz qual limite foi atingido:

| `error_code` | Exceção | Repetição automática |
| --- | --- | --- |
| `limite_minuto` | `LimitePorMinuto` | Sim: espera o `Retry-After` (no máximo 60 s) e tenta de novo, até `tentativas` vezes |
| `cota_404_ip` | `Cota404IP` | **Não.** Só libera à meia-noite de Brasília |
| `cota_404_cnpj` | `Cota404CNPJ` | **Não.** Trocar de IP não resolve, e tentar contornar fere os Termos |

## 2. Regras da consulta por chave (`/api/v1/consulta`)

| Regra | Detalhe | Erro da API | Conferido localmente? |
| --- | --- | --- | --- |
| Formato | 44 caracteres `[A-Z0-9]` (CNPJ alfanumérico, NT 2026.004). Espaços, pontos e traços são removidos | `chave_invalida` | Sim |
| Dígito verificador | Módulo 11, pesos 2 a 9; cada caractere vale `ASCII − 48` (`A` = 17) | `dv_invalido` | Sim |
| Só NF-e | Modelo **55**. NFC-e (65), CT-e (57), MDF-e (58) e outros não são consultados por chave | `tipo_nao_suportado` | Sim |
| Janela de datas | Mês/ano de emissão (posições 3 a 6 da chave) precisa ser o **mês corrente**, ou o **mês anterior se hoje for antes do dia 15**, no fuso de Brasília | `data_fora_da_janela` | Sim |
| Nota em contingência | Ainda não autorizada | HTTP `202`, `pendente` | Não (só a SEFAZ sabe) |
| Nota inexistente para a SEFAZ | Conta na cota de 404 | HTTP `404`, `nao_encontrada` | Não |
| `cache_only` | Só funciona com `X-Api-Key` | — | Sim (`somente_cache=True` sem chave é barrado) |

Exemplos da janela:

| Hoje (Brasília) | Meses aceitos |
| --- | --- |
| 5 de dezembro de 2026 | 11/2026 e 12/2026 |
| 14 de dezembro de 2026 | 11/2026 e 12/2026 |
| 15 de dezembro de 2026 | só 12/2026 |
| 3 de janeiro de 2027 | 12/2026 e 01/2027 |

`data_fora_da_janela` vem com dois campos extras, que o Danfly expõe em `ForaDaJanela.data_emissao` e `.janela_atual`:

```json
{"error": "data_fora_da_janela", "message": "...", "data_emissao": "01/2020", "janela_atual": "11/2026 ou 12/2026"}
```

Fora da janela, o caminho é enviar o XML para `/api/v1/danfe`, que não tem restrição de data.

## 3. Regras do envio de XML

| Endpoint | Aceita | Tamanho | Resposta |
| --- | --- | --- | --- |
| `/api/v1/danfe` | NF-e, NFC-e, CT-e, CT-e OS, MDF-e, CC-e e NFS-e Nacional; **qualquer data** | 1 XML de até **5 MB** (campo `xml`) | JSON com `pdf_base64`, ou PDF com `format=pdf` / `Accept: application/pdf` |
| `/api/v1/danfe/etiqueta` | **Só NF-e e NFC-e** | 1 XML de até 5 MB | Sempre PDF (100×150 mm, impressora térmica) |
| `/api/v1/danfe/simplificado` | **Só NF-e e NFC-e** | 1 XML de até 5 MB | Sempre PDF (A4) |
| `/api/v1/danfe/etiqueta-html` | **Só NF-e e NFC-e**; outros tipos são **ignorados sem aviso** | **1 a 20** XMLs | HTML autossuficiente para imprimir |

Detalhes que valem saber:

- **Tipo detectado sozinho.** O campo `tipo` (`nfe`, `nfce`, `cte`, `mdfe`, `cce`, `nfse`) é opcional. Se a API não reconhecer o documento, devolve `tipo_xml_invalido` pedindo o campo.
- **Recuperação de XML.** Se o arquivo não for um XML de nota, mas contiver uma chave, a API pode buscar a nota e responder com `recovery: true`, um campo `info` e os cabeçalhos `X-XML-Recovery: chave-extraida` e `X-Chave-Recuperada`. O Danfly marca `Documento.recuperado`.
- **Envelope da SEFAZ.** Se o XML vier dentro de um envelope de resposta da SEFAZ, a API extrai a nota e avisa em `aviso` e `envelope_origem` (cabeçalho `X-Envelope-Origem`).
- **Lista de chaves.** Se o arquivo for uma lista de chaves, a resposta pode ser `status: "multiplas_chaves"` com `chaves`, `ignoradas` e `message` (HTTP 200). Só entram chaves dos últimos 6 meses. O Danfly devolve `MultiplasChaves`.
- **Opções das etiquetas.** Vão no campo `opcoes`, como texto JSON:

| Opção | Padrão | Observação |
| --- | --- | --- |
| `mostrarEmitenteDestinatario` | `true` | |
| `ocultarCpfDestinatario` | `false` | |
| `mostrarProdutos` | `true` | |
| `colunasProdutos` | — | de **1 a 5** entre `cProd`, `xProd`, `NCM`, `CFOP`, `uCom`, `qCom`, `vUnCom`, `vProd` |
| `mostrarTotal` | `true` | |
| `mostrarInfCpl` | `false` | |
| `colunas` | — | só em `etiqueta-html`: 1, 2 ou 3 etiquetas por linha |

O Danfly confere o tamanho do arquivo, arquivo vazio, quantidade de XMLs e as opções **antes** de enviar (`OpcoesEtiqueta.validar`).

## 4. Rede e integração

| Regra | Consequência |
| --- | --- |
| **CORS** só libera origens do próprio `consultadanfe.com` | Não dá para chamar a API direto do navegador do seu usuário. Chame do seu servidor (o Danfly é feito para isso) |
| `503` quando a SEFAZ ou um serviço interno cai | A documentação recomenda espera crescente: o Danfly repete após 1 s, 2 s, 4 s e 8 s, ou após o `Retry-After`, se vier |
| `cota_serpro_servico` (503) | Teto diário do uso interno do aplicativo pago; não deveria aparecer na API pública. O Danfly não repete na hora |
| Erros com `X-Error-Code` | É o contrato estável. A mensagem pode mudar; o código não |

## 5. Acesso

- **Não precisa de cadastro nem de chave de API.**
- Existe o cabeçalho legado `X-Api-Key`. Quem já tem uma chave continua sem limites e pode usar `cache_only`, mas **não são emitidas chaves novas**. No Danfly: `ConsultaDanfe(api_key="...")` ou `danfly --api-key ...`.
- Para notas mais antigas que a janela, mais volume, documentos da própria empresa (com certificado A1) e webhooks, o serviço oferece um aplicativo pago, fora do escopo do Danfly.

## 6. O que os Termos de Uso proíbem

Resumo da seção 3 dos Termos. Usar a API significa aceitar essas regras.

- Usar o serviço para atividades ilegais ou fraudulentas.
- Consultar chaves que não sejam suas ou para as quais você não tenha autorização.
- Engenharia reversa, descompilação ou tentativa de obter o código-fonte.
- Usar bots, scripts ou automações que sobrecarreguem o servidor.
- Burlar mecanismos de segurança (reCAPTCHA, rate limit).
- Distribuir malware.
- Revender ou repassar o serviço como se fosse seu (white-label) sem autorização.

O serviço pode bloquear o acesso por IP, sem aviso, em caso de abuso. É fornecido "no estado em que se encontra", sem garantia de disponibilidade, de tempo de resposta da SEFAZ nem de suporte a todos os layouts de XML. O **XML autorizado é o documento fiscal**; o DANFE é só a representação gráfica, e os Termos pedem que você confira o DANFE com o XML antes de qualquer decisão fiscal.

**Como o Danfly fica dentro disso:** usa só os endpoints documentados, vem com o limitador ligado, nunca repete uma cota diária, não faz rodízio de IP nem de User-Agent (ele se identifica como `danfly/<versão> (+https://github.com/Davibzf/Danfly)`) e para o lote antes de esgotar a cota de 404.

## 7. Inconsistências encontradas na documentação

Anotadas para quem for integrar; o Danfly trata os dois lados.

1. **Janela de datas.** A tabela de limites diz "Mês atual" e o destaque do topo diz "Mês corrente", mas o texto e o erro da API aceitam também o mês anterior até o dia 14. Vale o que a API faz (testado): `janela_atual` vem como `"11/2026 ou 12/2026"` em 5 de dezembro.
2. **Bloqueio por CNPJ.** A tabela diz "bloqueio de 24 h"; o texto e a tabela de erros dizem "por até 24 h". O `Retry-After` da resposta é a fonte certa.
3. **Endpoint `/xml`.** Os cabeçalhos de recuperação (`X-XML-Recovery`, `X-Chave-Recuperada`) e a resposta `multiplas_chaves` são descritos como vindos de `/danfe` "ou `/xml`", mas `/xml` não está documentado. O Danfly não usa `/xml`; trata as duas respostas quando vêm de `/danfe`.
4. **Grupos de limite.** O destaque do topo mostra "60 req/min", mas em `/api/v1/danfe` e nas etiquetas o `X-RateLimit-Limit` vem como 500. São grupos diferentes, e o Danfly controla cada um separadamente.
5. **Unidades do reset.** `RateLimit` informa `reset` em segundos e `X-RateLimit-Reset` em horário Unix. Quem lê só um deles erra a conta se assumir a mesma unidade.
6. **Formato do 429.** A resposta `429` usa `error: "rate_limit_exceeded"` (por compatibilidade) e põe o motivo em `error_code`; os outros erros põem o código direto em `error`. O cabeçalho `X-Error-Code` é o único lugar consistente.
7. **Erros de validação e o limite por minuto.** A documentação não diz se um `400` conta no limite por minuto. Conta: o `remaining` cai a cada requisição recusada.
8. **`cota_serpro_servico`.** Aparece só na descrição do uso interno do aplicativo pago (teto diário de consultas fora do cache). Não deveria chegar à API pública, mas o Danfly o reconhece e não o repete.
