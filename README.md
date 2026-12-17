# Imob Hub — seu site de imóveis que se atualiza sozinho

Todo dia o sistema:

1. lê o estoque dos sites dos parceiros (Minha Casa/Tecimob e Abitare/WordPress);
2. compara com o dia anterior (novo, preço alterado, saiu do ar, voltou, dados alterados, preço diferente entre campo e descrição);
3. **regenera o seu site** com o estoque atualizado (imóvel vendido sai, preço novo entra);
4. manda o resumo no seu WhatsApp.

Cada imóvel no seu site tem o **seu** WhatsApp, com o código do imóvel na mensagem (ex.: `MC-196`, `AB-4521`), para você saber de qual parceiro veio.

## Segurança contra erro

- Site do parceiro fora do ar ou lista vindo pela metade: **nada é removido** do seu site e você recebe um aviso ❗.
- Um imóvel só sai do seu site depois de **sumir em 2 leituras seguidas** (configurável).
- Página que não abriu hoje não conta como "saiu do ar".
- Leitura vazia nunca apaga dados bons (fotos e campos já guardados ficam).
- O preço usado é o do **campo oficial** do parceiro; se o texto da descrição citar outro valor, você é avisado.

## Primeiro uso (no seu computador)

```bash
pip install -r requirements.txt
python -m unittest tests.test_all          # os 19 testes devem passar

# 1) CONFIRA a leitura de uma página real de cada parceiro
python run.py --check "https://minhacasaimoveisararas.com.br/imovel/casa-a-venda-no-bairro-jardim-jose-ometto-iii-em-araras-sp/196" --tipo tecimob
python run.py --check "<link de UM imovel da Abitare>" --tipo abitare

# 2) rodada completa, sem WhatsApp
python run.py --no-notify
# abra public/index.html no navegador
```

> O coletor da **Abitare** foi escrito sem eu ter visto o HTML bruto da página (só o texto). Confira o `--check`:
> preço, bairro, quartos, fotos e código. Se algum campo vier vazio ou errado, me mande a saída que eu ajusto.
> No Tecimob, confira se `fotos` traz a galeria inteira (a página mostra "23 Fotos").

## Configurar (`config.json`)

| Campo | O que é |
|---|---|
| `site.whatsapp` | **troque** pelo seu número com 55 + DDD (ex.: `5519991234567`) |
| `site.nome`, `corretor`, `creci`, `cor` | aparecem no site |
| `site.dominio` | endereço final do site (ex.: `https://seusite.com.br`); gera sitemap e links para o Google |
| `site.mostrar_endereco` | `false` = mostra só bairro/cidade (recomendado) |
| `sync.user_agent` | coloque seu e-mail, assim o parceiro sabe quem está lendo o site dele |
| `sync.delay_s` | pausa entre páginas (1 s é gentil com o servidor do parceiro) |
| `sources` | lista de parceiros. Para um novo Tecimob: copie uma linha e troque `id`, `nome` e `base_url` |

Parceiro novo em outro sistema (Jetimob, Vista, Kenlo...): é um arquivo novo em `imobhub/sources/` com duas funções, `discover` e `parse`, e uma linha em `sources/__init__.py`.

## WhatsApp do aviso

Escolha **um** serviço em `config.json` → `notify.provider` e coloque as chaves como variáveis de ambiente (ou *Secrets* do GitHub):

| provider | variáveis |
|---|---|
| `callmebot` (grátis, só para você) | `CALLMEBOT_APIKEY` (ativação: https://www.callmebot.com/blog/free-api-whatsapp-messages/) |
| `telegram` (grátis, 3 min) | `TELEGRAM_TOKEN` (do @BotFather); `notify.to` = seu código de conversa (`python run.py --telegram-id`) |
| `zapi` | `ZAPI_INSTANCE`, `ZAPI_TOKEN`, opcional `ZAPI_CLIENT_TOKEN` |
| `evolution` | `EVOLUTION_URL`, `EVOLUTION_INSTANCE`, `EVOLUTION_APIKEY` |
| `none` | só imprime e salva em `data/ultimo_resumo.txt` |

`notify.to` é o seu número (55 + DDD + número). Sem mudanças no dia, nenhuma mensagem é enviada (mude com `avisar_sem_mudancas`). Falhas sempre avisam.

## Rodar todo dia, de graça (GitHub Actions + GitHub Pages)

1. Crie um repositório **privado** no GitHub e suba esta pasta.
2. Settings → Pages → Source: **GitHub Actions**.
3. Settings → Secrets and variables → Actions: cadastre as chaves do WhatsApp escolhido.
4. Aba Actions → "Atualização diária" → **Run workflow** para testar. Depois roda sozinho às 04:00 (Brasília).
5. Domínio próprio: Settings → Pages → Custom domain, e preencha `site.dominio`.

O banco (`data/imob.db`) é guardado no próprio repositório a cada rodada; ele guarda o histórico de preços e de baixas.

Alternativa sem GitHub: um servidor/VPS com `cron` rodando `python run.py` e a pasta `public/` servida pelo seu hospedagem.

## Observações

- **Fotos**: o site usa as fotos direto dos servidores dos parceiros (sem copiar). Se o parceiro apagar a foto, ela some do seu site no dia seguinte. A parceria de vocês cobre o uso; se quiser baixar uma cópia local, dá para adicionar.
- **Textos dos parceiros** são exibidos com HTML escapado. Linhas da descrição com telefone/WhatsApp do parceiro (ex.: "Agende sua visita (19) 9...") são **removidas só no site**, para o contato ser o seu (`site.limpar_contatos`). O banco guarda o texto original.
- Para o Google: o sitemap só é gerado se `site.dominio` estiver preenchido.

## Guia rápido: esconder, incluir e juntar imóveis

**Esconder um imóvel (ex.: já vendido e o parceiro ainda não tirou)**
Abra `ocultar.txt` no GitHub, escreva o código do imóvel (ex.: `MC-196`) em uma linha nova e salve.
O código aparece na página do imóvel, em "Cód.". As letras são o parceiro (MC = Minha Casa, AB = Abitare,
MEU = imóvel seu) e o número é a referência do anúncio no site do parceiro.

**Incluir um imóvel seu**
Edite `meus_imoveis.json`: copie o bloco `EXEMPLO-1`, cole abaixo (com vírgula entre os blocos) e troque os dados.
Fotos: crie a pasta `fotos/<código>` (ex.: `fotos/101`) e coloque as imagens dentro, em ordem de nome.
Imóvel seu vendido: troque para `"ativo": false`.

**Imóvel repetido em dois parceiros**
O sistema junta sozinho quando os dados batem (mesmo bairro, preço parecido, quartos e área iguais) e mostra só um
(o que tem mais fotos; empatando, o seu primeiro e depois a ordem dos parceiros no `config.json`).
Você recebe um aviso no Telegram. Se juntou por engano, escreva os dois códigos numa linha de `nao_juntar.txt`.

Depois de qualquer mudança: Actions → Atualização diária → Run workflow (ou espere a rodada das 4h).
