# Linguo

Tradutor multilíngue para a web que desenvolvi em Python com Flask. Ele traduz textos enquanto você digita, traduz documentos inteiros (até livros em EPUB) e abre sites em modo leitura já traduzidos. As traduções vêm do Google Cloud Translation ou do DeepL, e a troca entre os dois é feita por uma linha no `.env`.

![Tela do tradutor no tema claro](docs/tradutor.png)

[Página do projeto](https://valmario.github.io/linguo/) · [Demonstração em vídeo (40 s)](docs/demonstracao.mp4)

## O que ele faz

No modo Texto, a tradução sai depois de uma pausa na digitação ou pelo botão Traduzir. O idioma de origem é detectado sozinho, e dá para inverter os idiomas, ouvir o texto em voz alta, copiar, compartilhar e favoritar. Cada tradução vai para o histórico, que tem busca. Os favoritos podem ser filtrados pelo idioma de destino e continuam guardados mesmo se a tradução for apagada do histórico.

No modo Documentos, o arquivo é traduzido em segundo plano, com barra de progresso, e volta para download no mesmo formato. Aceita TXT, DOCX, PDF, EPUB e HTML.

No modo Sites, basta colar o endereço de um artigo. O Linguo baixa a página, tira menus, rodapés e scripts e mostra o conteúdo traduzido, com a opção de ver o original embaixo de cada parágrafo.

Para redes sociais, o Linguo pode ser instalado no celular como app e aparece no menu Compartilhar do Android. No computador, uma extensão para Chrome, Edge e Brave traduz o texto selecionado em qualquer site.

Também tem tema claro e escuro, atalhos de teclado e layout para celular com navegação na parte de baixo da tela.

<p>
  <img src="docs/sites-escuro.png" alt="Modo Sites no tema escuro" width="640">
  <img src="docs/celular.png" alt="Linguo no celular" width="200">
</p>

## Tecnologias

| Parte | Ferramentas |
|---|---|
| Backend | Python 3.12+, Flask (blueprints e app factory), API REST |
| Banco | SQLAlchemy com SQLite, pronto para PostgreSQL, e migrações com Flask-Migrate |
| Segurança | Flask-WTF (CSRF), Flask-Limiter (limite de requisições), cabeçalhos CSP |
| Documentos | python-docx, pypdf, BeautifulSoup e lxml |
| Frontend | HTML, CSS e JavaScript puro (ES modules, Fetch API), ícones Lucide, fonte Inter |
| Testes | pytest e GitHub Actions |

## Como rodar

Requisitos: Python 3.12 ou mais novo.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Edite o `.env`:

| Variável | O que é |
|---|---|
| `SECRET_KEY` | Chave da sessão. Gere com `python -c "import secrets; print(secrets.token_hex(32))"`. Fora do modo debug, o app não inicia sem ela, porque sem uma chave fixa cada visitante perderia o acesso ao próprio histórico a cada reinício. |
| `TRANSLATION_PROVIDER` | `google` ou `deepl` |
| `GOOGLE_API_KEY` | Chave da Cloud Translation API (Basic/v2) |
| `DEEPL_API_KEY` | Chave da DeepL (as do plano Free terminam em `:fx`) |
| `MAX_CHARS` | Limite de caracteres por tradução (padrão 5000) |
| `RATELIMIT_TRANSLATE` | Limite por IP para tradução (padrão `40 per minute;2000 per day`) |

Depois:

```bash
flask --app app run --debug
```

O app abre em http://127.0.0.1:5000. Na primeira execução ele cria o banco SQLite em `instance/linguo.db`, já com as migrações aplicadas.

Para conseguir uma chave do Google, ative a Cloud Translation API no Google Cloud Console e crie a chave em APIs e serviços, Credenciais (restrinja a chave a essa API). Na DeepL, crie uma conta em deepl.com/pro-api e copie a chave em Conta, Chave de autenticação.

Sem chave, o app sobe normalmente e avisa que o serviço de tradução não está configurado. Ele nunca inventa uma tradução.

## Documentos

| Formato | Sai como | Observações |
|---|---|---|
| TXT | TXT | Mantém a divisão em parágrafos. |
| DOCX | DOCX | Mantém estilos de parágrafo, tabelas, cabeçalhos e rodapés. Negrito ou itálico no meio de uma frase se perde, porque o parágrafo assume o estilo do primeiro trecho. |
| PDF | DOCX | O texto é extraído página por página e o layout original não é refeito. PDFs digitalizados (só imagem) não têm texto e são recusados. |
| EPUB | EPUB | Traduz todos os capítulos preservando itálicos e links, mantém imagens e CSS e atualiza o idioma do livro. |
| HTML | HTML | Traduz os blocos de texto. Scripts, estilos e blocos `<pre>` ficam intactos. |

O tamanho máximo é configurável: `MAX_DOC_MB` (10 MB) e `MAX_DOC_CHARS` (600 mil caracteres, o tamanho de um livro grande). O arquivo original é apagado assim que a tradução termina, e o resultado fica disponível por `DOC_RETENTION_DAYS` dias. Cada visitante pode ter até 3 traduções em andamento, e um lote que falha por instabilidade do provedor é repetido até 3 vezes.

Um livro de 500 mil caracteres consome 500 mil caracteres da cota do provedor. Vale conferir a cota gratuita e o preço do Google e da DeepL antes de abrir o site ao público.

## Sites

O servidor só acessa endereços `http` e `https` nas portas 80 e 443 e recusa qualquer endereço que aponte para a rede interna, inclusive depois de redirecionamentos (proteção contra SSRF). Páginas que dependem de JavaScript ou de login, como X, Instagram, Facebook e TikTok, não podem ser lidas, e a mensagem de erro sugere copiar o texto do post para a aba Texto.

## Redes sociais

Para instalar no Android, abra o Linguo no Chrome do celular (com HTTPS) e toque em "Instalar app". Depois, em qualquer app, selecione um texto, toque em Compartilhar e escolha Linguo. Textos abrem no modo Texto e links sozinhos abrem no modo Sites. O iPhone não oferece esse destino de compartilhamento para apps web.

Para usar a extensão:

1. Acesse `chrome://extensions` e ative o Modo do desenvolvedor.
2. Clique em Carregar sem compactação e escolha a pasta `extension/`.
3. Nas opções da extensão, informe o endereço do seu Linguo (o padrão é `http://127.0.0.1:5000`).

Com ela instalada, clique com o botão direito num texto selecionado e escolha Traduzir com o Linguo (ou use `Alt+Shift+T`). Para a página inteira, clique com o botão direito e escolha Traduzir esta página, ou clique no ícone da extensão. A extensão não lê nada por conta própria: só abre o Linguo com o que você selecionou.

## Atalhos de teclado

| Atalho | Ação |
|---|---|
| `Ctrl` + `Enter` | Traduzir |
| `Alt` + `S` | Inverter idiomas |
| `Alt` + `C` | Copiar tradução |
| `Alt` + `L` | Ouvir tradução |
| `Alt` + `F` | Favoritar |
| `Alt` + `1` a `4` | Trocar de seção |

## API

| Método | Rota | Corpo ou parâmetros |
|---|---|---|
| POST | `/api/translate` | `{text, source: "auto"\|código, target, save?}` |
| POST | `/api/detect` | `{text}` |
| GET | `/api/languages` | |
| GET | `/api/history` | `?q=&limit=&offset=` |
| DELETE | `/api/history/{id}` | |
| DELETE | `/api/history` | apaga todo o histórico do visitante |
| GET | `/api/favorites` | `?q=&lang=&limit=&offset=` |
| POST | `/api/favorites` | `{translation_id}` ou `{source_text, translated_text, source_lang, target_lang}` |
| DELETE | `/api/favorites/{id}` | |
| POST | `/api/documents` | multipart com `file`, `source` e `target`; responde 202 com a tarefa |
| GET | `/api/documents` | tarefas do visitante |
| GET | `/api/documents/{id}` | status e progresso |
| GET | `/api/documents/{id}/download` | arquivo traduzido |
| DELETE | `/api/documents/{id}` | |
| POST | `/api/webpage` | `{url, source, target}`; responde com o título e os blocos traduzidos |

Os erros voltam como `{"error": "mensagem"}` com o status HTTP correspondente: 400 para validação, 429 para limite de requisições, 502 para credencial inválida e 503 quando o provedor está fora do ar. Requisições que alteram dados exigem o cabeçalho `X-CSRFToken`, que o frontend já envia.

## Como o código está organizado

```
app.py                       ponto de entrada
config.py                    configurações lidas do .env
app/__init__.py              app factory, extensões, logs e erros em JSON
app/models/                  Translation (histórico), Favorite e DocumentJob
app/routes/api.py            API de tradução, histórico e favoritos
app/routes/documents.py      API de documentos
app/routes/main.py           página, app instalável e compartilhamento
app/services/translator.py   interface TranslatorProvider, Google e DeepL
app/services/documents.py    leitura e regravação de TXT, DOCX, PDF, EPUB e HTML
app/services/webpage.py      download seguro e extração de páginas
app/templates/index.html
app/static/                  CSS, JavaScript, ícones e fonte (tudo servido localmente)
extension/                   extensão de navegador (Manifest V3)
migrations/                  migrações do banco
tests/                       testes com pytest
.github/workflows/ci.yml     testes automáticos a cada push
```

Para usar outro serviço de tradução, implemente `TranslatorProvider` em `app/services/translator.py` (métodos `translate`, `detect` e `languages`), registre a classe em `PROVIDERS` e coloque o nome em `TRANSLATION_PROVIDER`. O resto do código não muda.

## Segurança e desempenho

As chaves dos provedores ficam só no servidor, e o navegador nunca as recebe. Cada navegador ganha um identificador anônimo num cookie assinado e só enxerga o próprio histórico, os próprios favoritos e os próprios documentos.

O app usa proteção CSRF, limite de requisições por IP, limite de caracteres, validação dos códigos de idioma, consultas pelo ORM e cabeçalhos de segurança (incluindo uma CSP que bloqueia scripts de terceiros). As chamadas ao provedor têm timeout e um limite de chamadas simultâneas (`MAX_CONCURRENT_REQUESTS`), e a lista de idiomas fica em cache (`LANGUAGES_CACHE_TTL`).

No navegador, a tradução automática espera 650 ms sem digitação, cancela a requisição anterior e não repete uma tradução que já está na tela. Os erros ficam registrados em `instance/linguo.log`.

## Testes

```bash
pytest -q
```

São 32 testes. Eles cobrem tradução, detecção, histórico (incluindo a junção das traduções parciais feitas durante a digitação), favoritos, separação entre visitantes, validação, erros do provedor, os cinco formatos de documento, o bloqueio de endereços internos, o modo Sites, o compartilhamento, a chave secreta obrigatória e as migrações. Só a resposta HTTP do provedor e o download de páginas são simulados. O GitHub Actions roda tudo a cada push.

## Banco de dados e migrações

As mudanças no banco ficam versionadas em `migrations/`. Ao alterar um modelo:

```bash
flask --app app db migrate -m "descreva a mudança"   # gera a migração; revise o arquivo antes do commit
flask --app app db upgrade                           # aplica (o app também aplica ao iniciar)
```

Um banco criado por uma versão anterior, sem migrações, é reconhecido na primeira inicialização e marcado como atualizado, sem perder dados.

## Publicar no Render (plano gratuito)

O arquivo `render.yaml` já descreve o serviço.

1. Crie uma conta em render.com entrando com o GitHub.
2. Em New, Blueprint, escolha o repositório `Valmario/linguo` e confirme.
3. Quando o Render pedir, cole `GOOGLE_API_KEY` (ou `DEEPL_API_KEY` e troque `TRANSLATION_PROVIDER` para `deepl`). A `SECRET_KEY` é gerada sozinha.
4. Ao terminar o deploy, o app fica em `https://linguo.onrender.com` (ou o nome que o Render atribuir).

No plano gratuito o app dorme após 15 minutos sem acesso e leva cerca de 1 minuto para acordar. O disco é apagado a cada reinício, então histórico, favoritos e documentos somem. Para guardá-los, crie um PostgreSQL gratuito (por exemplo no Neon) e coloque o endereço em `DATABASE_URL`.

## Produção

Rode com `gunicorn -w 1 --threads 8 "app:create_app()"` atrás de HTTPS e defina `SESSION_COOKIE_SECURE=1`. Com um único processo, o limite de requisições, o cache de idiomas e as traduções de documentos ficam consistentes, porque estão na memória desse processo. Para usar mais de um processo, aponte `RATELIMIT_STORAGE_URI` para um Redis e troque as traduções de documentos, que hoje rodam em threads do próprio app, por uma fila (RQ ou Celery) com armazenamento de arquivos compartilhado.

Para PostgreSQL, instale `psycopg[binary]` e defina `DATABASE_URL=postgresql+psycopg://...`. Com mais de um servidor, rode `flask --app app db upgrade` no deploy.

Bloqueie também, no firewall, o tráfego de saída do servidor para redes privadas. Isso fecha a brecha de DNS rebinding no modo Sites.

## Próximos passos

Quero, no futuro, colocar o Linguo no ar como plataforma aberta ao público. Antes disso falta mover o limite de requisições e o cache para Redis, levar a tradução de documentos para uma fila e preservar negrito e itálico dentro das frases em arquivos DOCX.

## Autor

Desenvolvido por Valmário Lopes.

- GitHub: [github.com/Valmario](https://github.com/Valmario)
- LinkedIn: [linkedin.com/in/valmariolopes](https://www.linkedin.com/in/valmariolopes)
