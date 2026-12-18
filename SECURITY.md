# Segurança

## O que o Danfly envia e guarda

| Item | Para onde | Observação |
| --- | --- | --- |
| Chave de acesso | `consultadanfe.com`, em HTTPS | Só depois de passar na validação local |
| XML enviado | `consultadanfe.com`, em HTTPS | Contém dados fiscais do emitente e do destinatário: envie só notas que você tem direito de usar |
| `X-Api-Key` legada | Cabeçalho da requisição | Nunca é gravada em disco nem impressa; mensagens de erro e `repr()` do cliente a omitem |
| PDFs e XMLs baixados | Pasta escolhida | |
| Andamento do lote | `danfly-lote.json` e `danfly-resumo.csv` na mesma pasta | Chave, situação, código, mensagem e arquivo |

Não há telemetria. A única conexão de rede é com a URL base configurada.

## Proteções

- TLS sempre verificado (padrão do `httpx`); o Danfly não oferece opção para desligar.
- Respostas conferidas: PDF precisa começar com `%PDF-`, HTML precisa vir como `text/html`, base64 inválido vira `RespostaInesperada`.
- O estado do lote é gravado em arquivo temporário e trocado de uma vez (`os.replace`), para não corromper se o processo cair.
- Arquivos acima de 5 MB não são lidos para envio.
- A resposta da API é lida até 32 MB (`max_resposta_bytes`); acima disso a leitura para e vira `resposta_muito_grande`. Mensagens de erro externas são cortadas em 500 caracteres.
- Em `consultar()`, o campo `chave` da resposta e as chaves declaradas no XML (`Id` do `infNFe` e `chNFe` do protocolo) precisam ser a chave pedida; senão vira `chave_divergente` e o lote não salva nem marca a nota como `ok`. XML com DTD ou entidade é recusado.
- No `danfly-resumo.csv`, todo texto é gravado como literal: campo que começa com `=`, `+`, `-`, `@`, tabulação ou quebra de linha ganha um apóstrofo, e mensagens externas ficam numa linha só, com até 300 caracteres.
- Mensagens de erro vindas da API passam por `danfly.privacidade.mascarar_texto`: a `X-Api-Key` é removida e chave de acesso, CNPJ e CPF ficam só com o começo e o fim. A CLI aplica o mesmo às mensagens que imprime em `stderr`.

## Cuidados de quem usa

- Na CLI, passe a `X-Api-Key` por `DANFLY_API_KEY` ou `--pedir-api-key`. `--api-key` ainda funciona, com aviso, mas fica no histórico do shell e na lista de processos.
- `danfe` e as etiquetas enviam o XML inteiro (dados do emitente, do destinatário e dos itens) ao serviço. `consultar` e `lote` enviam só a chave. A tabela por comando está no README.
- Os Termos de Uso do serviço proíbem consultar chaves para as quais você não tem autorização.

## Relatar uma falha

Abra um [aviso de segurança privado](https://github.com/Davibzf/Danfly/security/advisories/new) no GitHub. Não publique detalhes em issue aberta antes da correção.
