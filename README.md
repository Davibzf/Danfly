<p align="center"><img src="docs/brand.png" alt="Danfly: DANFE pela API pública do Consulta DANFE, em Python, respeitando cada limite" width="100%"></p>

<p align="center">
  <a href="#instalar"><strong>Instalar</strong></a> ·
  <a href="docs/LIMITES.md">Limites da API</a> ·
  <a href="docs/ERROS.md">Códigos de erro</a> ·
  <a href="docs/API.md">Referência</a> ·
  <a href="LICENSE">Licença MIT</a>
</p>

<p align="center">
  <a href="https://github.com/Davibzf/Danfly/actions/workflows/ci.yml"><img src="https://github.com/Davibzf/Danfly/actions/workflows/ci.yml/badge.svg" alt="Testes"></a>
  <img src="https://img.shields.io/badge/Python-3.10%20a%203.13-3776AB" alt="Python 3.10 a 3.13">
  <img src="https://img.shields.io/badge/dependência-httpx-0A7B83" alt="Só httpx">
  <img src="https://img.shields.io/badge/CNPJ-alfanumérico-6C3FC5" alt="CNPJ alfanumérico">
</p>

O **Danfly** é um cliente Python (biblioteca + linha de comando) para a [API pública do Consulta DANFE](https://consultadanfe.com/api): baixa o DANFE de uma NF-e pela chave de acesso, gera o PDF de qualquer documento fiscal a partir do XML, monta etiquetas térmicas e DANFE simplificado e consulta listas inteiras de chaves sem estourar nenhuma cota.

> **Projeto não oficial.** O Danfly não tem vínculo com o Consulta DANFE. Ele só conversa com a API pública que o serviço documenta, dentro dos [Termos de Uso](https://consultadanfe.com/termos) dele. Se a API mudar, abra uma issue.

## Por que usar em vez de chamar a API na mão

| Na mão | Com o Danfly |
| --- | --- |
| Uma chave errada gasta requisição e conta no limite por minuto | Formato, dígito verificador (inclusive **CNPJ alfanumérico**, NT 2026.004), modelo 55 e **janela de datas** conferidos antes de enviar |
| `429` derruba o script | Espera o `Retry-After` do limite por minuto e repete; **nunca** insiste numa cota diária de 404 |
| `503` intermitente | Repete com espera crescente: 1 s, 2 s, 4 s, 8 s |
| Ler `X-Error-Code`, `error_code` e `error` | Uma exceção por família de erro, com `codigo`, `mensagem`, `retry_after` e os campos extras |
| Controlar 60/min e 500/min | Limitador local por grupo de endpoints, ajustado pelos cabeçalhos `RateLimit` de cada resposta |
| Lote que para no meio | Lote **retomável**, que para antes da cota de 404 do IP e pula o emitente bloqueado |

## Instalar

```bash
pip install "danfly @ git+https://github.com/Davibzf/Danfly@v1.0.0"
```

Ou baixe o `.whl` da [última versão](https://github.com/Davibzf/Danfly/releases/latest) e rode `pip install danfly-1.0.0-py3-none-any.whl`. Precisa de Python 3.10 ou mais novo; a única dependência é o `httpx`.

## Linha de comando

```bash
danfly validar 35261211222333000181550010000001231123456780
```

```
✓ 35261211222333000181550010000001231123456780
  NF-e · UF 35 · 12/2026 · emitente 11222333000181 · série 001 · número 123
  Pode ser consultada por chave agora.
```

| Comando | O que faz |
| --- | --- |
| `danfly validar CHAVE...` | Confere as chaves **sem chamar a API**: formato, DV, modelo e se estão na janela de hoje |
| `danfly consultar CHAVE [-o arquivo.pdf] [--xml]` | DANFE da NF-e pela chave; `--xml` salva o XML ao lado |
| `danfly danfe nota.xml [--tipo nfe\|nfce\|cte\|mdfe\|cce\|nfse]` | PDF a partir do XML, de qualquer data |
| `danfly etiqueta nota.xml` | Etiqueta térmica 100×150 mm |
| `danfly simplificado nota.xml` | DANFE simplificado em A4 |
| `danfly etiquetas *.xml [--colunas 2] [-o etiquetas.html]` | Várias etiquetas numa página HTML para imprimir; acima de 20, gera uma página a cada 20 |
| `danfly lote chaves.txt [-p pasta]` | Consulta uma lista (txt ou csv) e salva `pasta/AAAA-MM/<chave>.pdf` e `.xml` |
| `danfly limites` | Mostra os limites e a janela de datas de hoje |

Etiquetas aceitam `--sem-emitente`, `--ocultar-cpf`, `--sem-produtos`, `--colunas-produtos xProd,qCom,vProd`, `--sem-total` e `--inf-cpl`.

**Códigos de saída:** `0` deu certo · `1` a API recusou ou falhou · `2` entrada inválida · `3` limite ou cota atingido.

### O que cada comando envia

Tudo vai para `consultadanfe.com`, em HTTPS, um serviço de terceiros sem vínculo com o Danfly. Só envie notas que você tem direito de consultar.

| Comando | Vai para a API | Fica só no seu computador |
| --- | --- | --- |
| `validar`, `limites` | Nada: não abrem conexão | Tudo |
| `consultar`, `lote` | A chave de acesso (44 caracteres) e o formato pedido | O arquivo de chaves, o andamento e o resumo do lote |
| `danfe` | O **XML inteiro**, com emitente, destinatário (CPF/CNPJ, endereço), itens e valores, e o nome do arquivo | O caminho da pasta |
| `etiqueta`, `simplificado`, `etiquetas` | O **XML inteiro** de cada nota e as opções da etiqueta | O caminho da pasta |

Para conferir chaves sem enviar nada, use `danfly validar`. Não há geração de DANFE local: se o XML não pode sair da empresa, use um gerador de DANFE instalado na sua máquina em vez do `danfe` e das etiquetas.

### X-Api-Key legada

Quem tem uma `X-Api-Key` antiga pode passá-la pela variável de ambiente `DANFLY_API_KEY` ou digitá-la sem eco com `--pedir-api-key`. O argumento `--api-key` continua aceito por compatibilidade, mas fica no histórico do shell e na lista de processos; a CLI avisa quando ele é usado. A chave vai só no cabeçalho `X-Api-Key` e é tirada das mensagens de erro.

## Biblioteca

```python
from danfly import ConsultaDanfe, ForaDaJanela, NaoEncontrada, LimiteExcedido

with ConsultaDanfe() as api:
    try:
        doc = api.consultar("35261211222333000181550010000001231123456780")
    except ForaDaJanela as erro:
        print(f"Emitida em {erro.data_emissao}; a consulta aceita {erro.janela_atual}. Envie o XML.")
    except NaoEncontrada:
        print("A SEFAZ não devolveu essa nota (e isso contou na cota de 404).")
    except LimiteExcedido as erro:
        print(f"{erro.codigo}: tente de novo em {erro.retry_after} s")
    else:
        doc.salvar_pdf("danfe.pdf")
        doc.salvar_xml("nota.xml")
        print(doc.limite)  # InfoLimite(limite=60, restantes=59, reinicia_em=60)
```

Gerar PDF de um XML (qualquer data, qualquer DF-e) e etiquetas:

```python
from pathlib import Path
from danfly import ConsultaDanfe, OpcoesEtiqueta

with ConsultaDanfe() as api:
    api.danfe(Path("cte.xml")).salvar_pdf("dacte.pdf")

    opcoes = OpcoesEtiqueta(ocultar_cpf_destinatario=True, colunas_produtos=["xProd", "qCom", "vProd"])
    Path("etiqueta.pdf").write_bytes(api.etiqueta(Path("nota.xml"), opcoes))

    paginas = api.etiquetas_html_em_lotes(sorted(Path("xmls").glob("*.xml")), OpcoesEtiqueta(colunas=3))
```

Lote retomável:

```python
from danfly import ConsultaDanfe
from danfly.lote import consultar_lote, ler_linhas

with ConsultaDanfe() as api:
    resultado = consultar_lote(api, ler_linhas("chaves.csv"), "danfes")
print(resultado.contagem, resultado.interrompido)
```

Todas as exceções herdam de `ConsultaDanfeError`. Decida pelo atributo `codigo`, que é o mesmo `X-Error-Code` da API e o contrato estável dela. A lista completa está em [docs/ERROS.md](docs/ERROS.md).

## Limites da API (resumo)

| Regra | Valor |
| --- | --- |
| `/api/v1/consulta` por IP | 60 requisições por minuto |
| `/api/v1/danfe` e etiquetas por IP | 500 requisições por minuto |
| Respostas 404 por IP | 500 por dia, liberadas à meia-noite de Brasília |
| Respostas 404 por CNPJ emitente | 500 por dia, de qualquer IP; bloqueio de até 24 h |
| Consulta por chave | Só **NF-e (modelo 55)** do **mês corrente**; do mês anterior só até o **dia 14** |
| Mesma chave, mesmo IP, em 5 min | Conta uma vez só |
| XML | Até 5 MB; etiquetas em HTML: de 1 a 20 XMLs |
| CORS | Só o próprio site: chame a API do servidor, não do navegador |
| Cadastro e chave | Não precisa. Chaves `X-Api-Key` antigas continuam valendo, mas não há novas |

Tudo, com as regras dos Termos de Uso e as inconsistências que encontrei na documentação, em **[docs/LIMITES.md](docs/LIMITES.md)**.

## Uso responsável

Os Termos de Uso do Consulta DANFE proíbem robôs que sobrecarreguem o servidor, contornar limites ou o reCAPTCHA, consultar chaves para as quais você não tem autorização e revender o serviço sem autorização. O Danfly foi feito para ficar dentro dessas regras: o limitador vem ligado, as cotas diárias nunca são forçadas e não há rodízio de IP nem de identificação. Não desligue essas proteções para ir além do que a API pública oferece; para volume maior, notas antigas ou da própria empresa, o serviço tem um plano pago.

## Desenvolvimento

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

```bash
ruff check . && ruff format --check .
```

Os testes não chamam a API (usam `httpx.MockTransport`). Para duas sondas reais e baratas, que só provocam erros de validação, rode `pytest -m live`. Mais em [CONTRIBUTING.md](CONTRIBUTING.md).

---

<p align="center">Feito por <a href="https://github.com/Davibzf">Davi Bezerra Fraga</a> · <a href="https://www.bezratech.com.br">Bezratech</a></p>
