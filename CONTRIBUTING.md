# Como contribuir

1. Crie um ambiente e instale em modo de desenvolvimento:

   ```bash
   python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
   ```

2. Rode os testes e o lint:

   ```bash
   pytest && ruff check . && ruff format --check .
   ```

3. Mudou algo que a API faz? Atualize `docs/LIMITES.md` ou `docs/ERROS.md` com a data em que conferiu, e o teste correspondente.

## Regras do projeto

- Os testes **não** chamam a API: use `httpx.MockTransport` (veja `tests/conftest.py`).
- As sondas reais (`pytest -m live`) só podem provocar **erros de validação**, que não gastam a cota de 404. Nada de chaves de terceiros.
- Não aceito mudanças que contornem limites, cotas ou reCAPTCHA, que façam rodízio de IP ou de identificação, nem que usem endpoints não documentados. Isso fere os Termos de Uso do serviço.
- Código, mensagens e documentação em português do Brasil.
