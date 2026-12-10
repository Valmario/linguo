# Linguo — Tradutor multilíngue

Aplicação web de tradução com Flask, SQLAlchemy e JavaScript puro. Traduz entre os idiomas suportados pelo provedor configurado (Google Cloud Translation ou DeepL), com detecção automática, histórico, favoritos, voz, compartilhamento, atalhos e tema claro/escuro.

O tradutor tem três modos:

- **Texto:** tradução enquanto você digita.
- **Documentos:** TXT, DOCX, PDF, EPUB (livros) e HTML, processados em segundo plano com barra de progresso.
- **Sites:** a página em modo leitura, com a opção de ver o original lado a lado.

Para redes sociais há dois atalhos: o app instalável recebe textos pelo "Compartilhar" do celular, e a extensão de navegador traduz o texto selecionado em qualquer site.

## Instalação

Requisitos: Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Edite o `.env`:

| Variável | O que é |
|---|---|
| `SECRET_KEY` | Chave da sessão. Gere com `python -c "import secrets; print(secrets.token_hex(32))"`. Obrigatória fora do modo debug: sem ela o app não inicia, para não apagar o vínculo de cada visitante com o histórico a cada reinício. |
| `TRANSLATION_PROVIDER` | `google` ou `deepl` |
| `GOOGLE_API_KEY` | Chave da Cloud Translation API (Basic/v2) |
| `DEEPL_API_KEY` | Chave da DeepL (chaves do plano Free terminam em `:fx`) |
| `MAX_CHARS` | Limite de caracteres por tradução (padrão 5000) |
| `RATELIMIT_TRANSLATE` | Limite por IP para tradução (padrão `40 per minute;2000 per day`) |

Execute:

```bash
flask --app app run --debug
```

Acesse http://127.0.0.1:5000. O banco SQLite é criado em `instance/linguo.db` na primeira execução, já com as migrações aplicadas.

### Obtendo uma chave

- **Google:** no Google Cloud Console, ative a *Cloud Translation API*, crie uma chave em *APIs e serviços → Credenciais* e restrinja-a a essa API.
- **DeepL:** crie uma conta em deepl.com/pro-api; a chave está em *Conta → Chave de autenticação*.

Sem chave, o app sobe normalmente e mostra "Serviço de tradução não configurado". Nenhuma tradução é simulada.

## Documentos

| Formato | Saída | Observações |
|---|---|---|
| TXT | TXT | Mantém a divisão em parágrafos. |
| DOCX | DOCX | Mantém estilos de parágrafo, tabelas, cabeçalhos e rodapés. Negrito ou itálico no meio de uma frase se perde (o parágrafo assume o estilo do primeiro trecho). |
| PDF | DOCX | Extrai o texto página por página. O layout original não é reconstruído. PDFs digitalizados (só imagem) não têm texto e são recusados. |
| EPUB | EPUB | Traduz todos os capítulos preservando as tags (itálico, links), mantém imagens e CSS e atualiza o idioma do livro. |
| HTML | HTML | Traduz os blocos de texto; scripts, estilos e `<pre>` ficam intactos. |

Os limites são configuráveis: `MAX_DOC_MB` (10 MB) e `MAX_DOC_CHARS` (600 mil caracteres, o tamanho de um livro grande). O original é apagado assim que a tradução termina, e o resultado fica disponível por `DOC_RETENTION_DAYS` dias. Cada visitante pode ter até 3 traduções em andamento ao mesmo tempo, e lotes com falha temporária do provedor são repetidos até 3 vezes.

**Custo:** um livro de 500 mil caracteres consome isso da cota do provedor. Confira a cota gratuita e o preço atual do Google e da DeepL antes de abrir o site ao público.

## Sites

Cole o endereço e o Linguo baixa a página, extrai o conteúdo principal (sem menus, rodapés e scripts) e traduz em modo leitura.

- O servidor só acessa `http`/`https` nas portas 80 e 443, e recusa endereços que apontem para redes internas (proteção contra SSRF), inclusive após redirecionamentos.
- Páginas que dependem de JavaScript ou de login (X, Instagram, Facebook, TikTok) não podem ser lidas. A mensagem de erro orienta a copiar o texto.
- Em produção, bloqueie também, no firewall, o tráfego de saída do servidor para redes privadas (proteção contra DNS rebinding).

## Redes sociais

**App instalável (Android):** abra o Linguo no Chrome do celular em HTTPS e toque em "Instalar app". Depois, em qualquer app (Instagram, X, WhatsApp), selecione o texto, toque em **Compartilhar** e escolha **Linguo**. Textos abrem no modo Texto; links sozinhos abrem no modo Sites. O iPhone não oferece esse destino de compartilhamento para apps web.

**Extensão de navegador (Chrome, Edge, Brave):**

1. Acesse `chrome://extensions` e ative o **Modo do desenvolvedor**.
2. Clique em **Carregar sem compactação** e escolha a pasta `extension/`.
3. Nas opções da extensão, informe o endereço do seu Linguo (padrão `http://127.0.0.1:5000`).

Com a extensão instalada:

- Clique com o botão direito num texto selecionado e escolha **Traduzir com o Linguo**, ou use `Alt+Shift+T`.
- Clique com o botão direito na página e escolha **Traduzir esta página**, ou clique no ícone da extensão.

A extensão não lê nada sozinha: ela só abre o Linguo com o texto que você selecionou.

## Testes

```bash
pytest -q
```

Os testes cobrem tradução, detecção, histórico (incluindo a junção de traduções parciais da digitação), favoritos, isolamento entre visitantes, validação, erros do provedor, os cinco formatos de documento, o bloqueio de endereços internos, o modo leitura e o compartilhamento. Só a resposta HTTP do provedor e o download de páginas são simulados.

## Estrutura

```
app.py                     ponto de entrada
config.py                  configurações (lidas do .env)
app/__init__.py            factory, extensões, logs, erros JSON
app/models/                Translation (histórico) e Favorite
app/routes/api.py          API REST
app/routes/main.py         página
app/services/translator.py interface TranslatorProvider + Google e DeepL
app/services/language_detector.py
app/services/documents.py  extração/regravação de TXT, DOCX, PDF, EPUB, HTML + tarefas
app/services/webpage.py    download seguro e extração de páginas
app/routes/documents.py    API de documentos
extension/                 extensão de navegador (Manifest V3)
app/templates/index.html
app/static/                CSS, JS, ícones Lucide e fonte Inter (servidos localmente)
migrations/                 migrações do banco (Flask-Migrate/Alembic)
tests/                     testes (pytest)
.github/workflows/ci.yml   testes automáticos a cada push
```

## API

| Método | Rota | Corpo / parâmetros |
|---|---|---|
| POST | `/api/translate` | `{text, source: "auto"\|código, target, save?}` |
| POST | `/api/detect` | `{text}` |
| GET | `/api/languages` | — |
| GET | `/api/history` | `?q=&limit=&offset=` |
| DELETE | `/api/history/{id}` | — |
| DELETE | `/api/history` | apaga todo o histórico do visitante |
| GET | `/api/favorites` | `?q=&lang=&limit=&offset=` |
| POST | `/api/favorites` | `{translation_id}` ou `{source_text, translated_text, source_lang, target_lang}` |
| DELETE | `/api/favorites/{id}` | — |
| POST | `/api/documents` | multipart: `file`, `source`, `target` → tarefa (202) |
| GET | `/api/documents` | tarefas do visitante |
| GET | `/api/documents/{id}` | status e progresso |
| GET | `/api/documents/{id}/download` | arquivo traduzido |
| DELETE | `/api/documents/{id}` | — |
| POST | `/api/webpage` | `{url, source, target}` → título e blocos traduzidos |

Os erros voltam como `{"error": "mensagem"}` com o status HTTP adequado (400 validação, 429 limite, 502 credencial inválida, 503 provedor indisponível ou fora do ar). Requisições que alteram dados exigem o cabeçalho `X-CSRFToken` (o frontend já envia).

## Trocar de provedor

Implemente `TranslatorProvider` em `app/services/translator.py` (métodos `translate`, `detect` e `languages`), registre-o em `PROVIDERS` e defina `TRANSLATION_PROVIDER` no `.env`. Nenhuma outra parte do código muda.

## Segurança e desempenho

- As chaves ficam só no servidor (`.env`). O frontend nunca as vê.
- Cada navegador recebe um identificador anônimo em cookie assinado e só enxerga o próprio histórico e os próprios favoritos.
- CSRF (Flask-WTF), limite de requisições (Flask-Limiter), limite de caracteres, validação de idioma por regex, consultas via ORM, cabeçalhos de segurança.
- Timeout nas chamadas ao provedor e um semáforo que limita chamadas simultâneas (`MAX_CONCURRENT_REQUESTS`).
- A lista de idiomas fica em cache (`LANGUAGES_CACHE_TTL`). No frontend: debounce de 650 ms, cancelamento da requisição anterior e nenhuma requisição repetida para o mesmo texto.
- Logs de erro em `instance/linguo.log`.

## Produção

- Use `gunicorn -w 1 --threads 8 "app:create_app()"` atrás de HTTPS e defina `SESSION_COOKIE_SECURE=1`. Um processo com várias threads mantém coerentes o limite de requisições, o cache de idiomas e as traduções de documentos (que ficam na memória do processo); só aumente `-w` depois de mover isso para Redis e uma fila.
- Com mais de um worker, aponte `RATELIMIT_STORAGE_URI` para Redis.
- As traduções de documentos rodam em threads do próprio processo (2 por vez). Uma tarefa em andamento durante um reinício é marcada como interrompida. Com vários servidores, troque por uma fila (RQ ou Celery) e por um armazenamento de arquivos compartilhado.
- PostgreSQL: instale `psycopg[binary]` e defina `DATABASE_URL=postgresql+psycopg://...`. As migrações são aplicadas na inicialização. Com mais de um servidor, rode `flask --app app db upgrade` no deploy.

## Banco de dados e migrações

O esquema é versionado em `migrations/` (Flask-Migrate). Ao alterar um modelo:

```bash
flask --app app db migrate -m "descreva a mudança"   # gera a migração; revise o arquivo antes de commitar
flask --app app db upgrade                           # aplica (o app também aplica ao iniciar)
```

Bancos criados por versões anteriores (sem migrações) são reconhecidos e marcados como atualizados na primeira inicialização, sem perder dados.

## Atalhos

`Ctrl+Enter` traduzir (no modo Sites, traduz a página) · `Alt+S` inverter idiomas · `Alt+C` copiar · `Alt+L` ouvir · `Alt+F` favoritar · `Alt+1–4` trocar de seção

## Autor

Desenvolvido por **Valmário Lopes** · [GitHub](https://github.com/Valmario) · [LinkedIn](https://www.linkedin.com/in/valmariolopes)
