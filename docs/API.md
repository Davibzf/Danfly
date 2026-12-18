# Referência da biblioteca

```python
from danfly import ConsultaDanfe, OpcoesEtiqueta, Chave
```

## `ConsultaDanfe(...)`

| Parâmetro | Padrão | Para quê |
| --- | --- | --- |
| `url_base` | `https://consultadanfe.com` | Endereço da API |
| `api_key` | `None` | `X-Api-Key` legada. Com ela, o limitador local é desligado e `somente_cache` passa a valer. Leia de uma variável de ambiente (`os.environ["DANFLY_API_KEY"]`), não deixe no código |
| `timeout` | `60.0` | Segundos por requisição |
| `tentativas` | `3` | Repetições para `limite_minuto`, `503` e falhas de rede |
| `validar_localmente` | `True` | Confere chave, modelo e janela antes de `consultar()` |
| `respeitar_limites` | `True` | Liga o `LimitadorLocal` (60/min e 500/min) |
| `limitador` | novo | Um `LimitadorLocal` para dividir entre vários clientes (ou threads) |
| `transport` | `None` | Transporte `httpx` (testes, proxy) |
| `dormir` | `time.sleep` | Função de espera (testes) |
| `max_resposta_bytes` | `33554432` (32 MB) | Maior resposta lida; acima disso, `RespostaInesperada` com `resposta_muito_grande` |
| `user_agent` | `danfly/<versão> (+https://github.com/Davibzf/Danfly)` | Identificação enviada à API |

Use com `with` para fechar a conexão, ou chame `close()`. O atributo `ultimo_limite` guarda o último `InfoLimite` recebido.

### Métodos

| Método | Endpoint | Devolve |
| --- | --- | --- |
| `consultar(chave, *, formato="json", somente_cache=False)` | `POST /api/v1/consulta` | `Documento` (com `xml`; sem `xml` se `formato="pdf"`) |
| `danfe(xml, *, tipo=None, formato="json")` | `POST /api/v1/danfe` | `Documento` ou `MultiplasChaves` |
| `etiqueta(xml, opcoes=None)` | `POST /api/v1/danfe/etiqueta` | `bytes` (PDF 100×150 mm) |
| `simplificado(xml, opcoes=None)` | `POST /api/v1/danfe/simplificado` | `bytes` (PDF A4) |
| `etiquetas_html(xmls, opcoes=None)` | `POST /api/v1/danfe/etiqueta-html` | `str` (HTML), de 1 a 20 XMLs |
| `etiquetas_html_em_lotes(xmls, opcoes=None)` | o mesmo, em grupos de 20 | `list[str]` |

`xml` pode ser `Path` (ou caminho em texto), `bytes` ou o próprio XML em `str`.

## `Documento`

| Campo | Conteúdo |
| --- | --- |
| `pdf` | Bytes do PDF (sempre começa com `%PDF-`; o Danfly confere) |
| `chave`, `tipo` | Chave e tipo (`nfe`, `nfce`, `cte`, `cteos`, `mdfe`, `cce`, `nfse`) |
| `xml` | Bytes do XML autorizado, quando a API envia |
| `recuperado`, `info` | A API recuperou a nota a partir de um arquivo quebrado |
| `aviso`, `envelope_origem` | A API tirou a nota de um envelope da SEFAZ |
| `limite` | `InfoLimite` da resposta |
| `bruto` | Demais campos do JSON (sem os base64) |

Métodos `salvar_pdf(caminho)` e `salvar_xml(caminho)` criam as pastas que faltarem.

## `MultiplasChaves`

`chaves: list[str]`, `ignoradas: int`, `mensagem: str`, `limite`. Vem de `danfe()` quando o arquivo enviado é uma lista de chaves.

## `OpcoesEtiqueta`

Campos em Python (`None` = padrão da API): `mostrar_emitente_destinatario`, `ocultar_cpf_destinatario`, `mostrar_produtos`, `colunas_produtos` (1 a 5 de `COLUNAS_PRODUTOS`), `mostrar_total`, `mostrar_inf_cpl` e `colunas` (1 a 3, só HTML). `para_json()` gera o texto com os nomes da API (`mostrarTotal`...), validando antes.

## `Chave`

```python
c = Chave.de("3526 1211 2223 3300 0181 5500 1000 0001 2311 2345 6780")
c.valor, c.uf, c.ano, c.mes, c.competencia, c.cnpj, c.modelo, c.nome_modelo, c.serie, c.numero, c.tipo_emissao
c.na_janela()  # está na janela de hoje?
c.checar_consulta()  # levanta o mesmo erro que a API daria
```

Funções soltas em `danfly.chave`: `digito_verificador(43_caracteres)`, `extrair_chaves(linhas)`, `meses_da_janela(hoje=None)`, `normalizar(texto)`.

## `InfoLimite` e `LimitadorLocal`

`InfoLimite(limite, restantes, reinicia_em)` sai de `InfoLimite.dos_cabecalhos(headers)`. `LimitadorLocal` tem `aguardar(grupo)`, `informar(grupo, info)` e `bloquear(grupo, segundos)`, com os grupos `"consulta"` (60/min) e `"danfe"` (500/min). É seguro entre threads: compartilhe um só entre clientes para respeitar o limite do IP.

## Lote (`danfly.lote`)

```python
consultar_lote(cliente, linhas, pasta, *, salvar_xml=True, max_404=450, repetir_404=False, progresso=None) -> ResultadoLote
triar(linhas) -> Triagem  # consultaveis, fora_da_janela, modelo_nao_suportado, dv_invalido
```

Arquivos na pasta: `AAAA-MM/<chave>.pdf` e `.xml`, `danfly-lote.json` (andamento) e `danfly-resumo.csv` (separado por `;`, abre no Excel).

| Situação | Significado | Consulta de novo ao retomar? |
| --- | --- | --- |
| `ok` | PDF salvo | Não |
| `nao_encontrada` | 404 da SEFAZ | Não (só com `repetir_404`) |
| `pendente` | Contingência | Sim |
| `fora_da_janela` | Emitida fora da janela | Não |
| `modelo_nao_suportado` | Não é NF-e | Não |
| `dv_invalido` | Dígito verificador errado | Não |
| `cnpj_bloqueado` | Cota de 404 do emitente | Sim |
| `erro` | Outro erro | Sim |
