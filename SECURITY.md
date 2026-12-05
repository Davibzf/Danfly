# Segurança

## O que o Danfly envia e guarda

| Item | Para onde | Observação |
| --- | --- | --- |
| Chave de acesso | `consultadanfe.com`, em HTTPS | Só depois de passar na validação local |
| XML enviado | `consultadanfe.com`, em HTTPS | Contém dados fiscais do emitente e do destinatário: envie só notas que você tem direito de usar |
| `X-Api-Key` legada | Cabeçalho da requisição | Nunca é gravada em disco nem impressa |
| PDFs e XMLs baixados | Pasta escolhida | |
| Andamento do lote | `danfly-lote.json` e `danfly-resumo.csv` na mesma pasta | Chave, situação, código, mensagem e arquivo |

Não há telemetria. A única conexão de rede é com a URL base configurada.

## Proteções

- TLS sempre verificado (padrão do `httpx`); o Danfly não oferece opção para desligar.
- Respostas conferidas: PDF precisa começar com `%PDF-`, HTML precisa vir como `text/html`, base64 inválido vira `RespostaInesperada`.
- O estado do lote é gravado em arquivo temporário e trocado de uma vez (`os.replace`), para não corromper se o processo cair.
- Arquivos acima de 5 MB não são lidos para envio.

## Cuidados de quem usa

- Para passar a `X-Api-Key` na CLI sem deixá-la no histórico, prefira a biblioteca lendo de uma variável de ambiente.
- Os Termos de Uso do serviço proíbem consultar chaves para as quais você não tem autorização.

## Relatar uma falha

Abra um [aviso de segurança privado](https://github.com/Davibzf/Danfly/security/advisories/new) no GitHub. Não publique detalhes em issue aberta antes da correção.
