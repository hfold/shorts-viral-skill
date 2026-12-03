# shorts-viral

Una skill per Claude Code che trova gli **YouTube Shorts che funzionano davvero in una nicchia**, li ordina in base a **quanto hanno superato la mediana del proprio canale** e ne estrae il **gancio parlato** dai sottotitoli automatici. Poi trasforma gli schemi trovati in ganci tuoi da girare.

È pensata per nicchie **non in inglese**: la lingua predefinita è l'italiano, ma è un parametro. Lavora sugli Shorts perché lì view e sottotitoli sono pubblici e non serve login. I ganci dei video brevi sono gli stessi su Reels e TikTok.

## Perché

- **Le view assolute non dimostrano nulla.** 400mila view su un canale da 2 milioni sono un martedì qualsiasi. 400mila su un canale che di solito ne fa 10mila sono un segnale. Qui ogni Short viene valutato con il suo **multiplo sulla mediana degli ultimi 40 Shorts del canale**.
- **La ricerca per parole chiave perde i creator migliori.** Chi scrive titoli-gancio ("UOVA CINESI ⤵️") non mette "nutrizionista" nel titolo. Per questo i canali si trovano con le **pagine hashtag** (solo Shorts, ordinati per popolarità), con i **canali che conosci già** e seguendo le **collaborazioni**.
- **Il gancio è quello detto, non quello scritto.** Vengono prese le parole pronunciate nei primi 3 secondi, dai sottotitoli automatici nella lingua della nicchia.
- **Niente punteggi finti.** Gli script misurano caratteristiche semplici e verificabili (numero, domanda, avvertimento, rivolgersi a "te", lunghezza…) e le confrontano tra il terzo migliore e il terzo peggiore. Il nome della formula di ogni gancio lo assegna Claude leggendo il testo.

## Installazione

Come plugin, in Claude Code:

```
/plugin marketplace add hfold/shorts-viral-skill
/plugin install shorts-viral
```

Oppure a mano:

```bash
git clone https://github.com/hfold/shorts-viral-skill.git
cp -r shorts-viral-skill/skills/shorts-viral ~/.claude/skills/
```

Requisiti: Python 3.9 o successivo, [yt-dlp](https://github.com/yt-dlp/yt-dlp) e, per i fogli di anteprime, Pillow:

```bash
python -m pip install --user -U yt-dlp pillow
```

La skill è stata provata con yt-dlp 2026.11.23 (`requirements.txt`). Non è bloccata su una versione precisa, perché YouTube cambia spesso e yt-dlp va tenuto aggiornato. `run.py` avvisa se la versione installata è più vecchia, e se è diversa da quella del giro precedente o da quella con cui è iniziato il giro in corso. La versione usata in ogni passo resta scritta in `run.md`.

Test (non usano la rete): `python -m unittest discover tests`

## Uso

In Claude Code: `/shorts-viral` oppure *"cosa funziona negli Shorts della mia nicchia?"*. Funziona con **qualsiasi settore**.

È una **procedura guidata, un passo alla volta**, uguale in ogni sessione. La tiene `run.py`: salva lo stato in `run.json`, fa sempre le stesse domande (definite in `steps.json`), non lascia eseguire un passo che non hai confermato o se manca quello prima, e scrive da solo `run.md` con scelte, comandi e risultati. Se esiste un giro precedente dello stesso settore, le sue risposte vengono proposte come predefinite. Puoi interrompere e riprendere in un'altra sessione: `run.py status` dice a che punto sei.

| passo | tipo | cosa fa |
| --- | --- | --- |
| 0 Setup | domande | settore, lingua, obiettivo, tua dimensione, nomi che conosci |
| 1 Fonti | script `discover.py` | trova i canali da hashtag, ricerche per parole chiave e canali seme |
| 2 Selezione | giudizio | Claude compila `keep_candidates.tsv` (tieni/scarta, gruppo, motivo), tu controlli, `run.py check 2` lo valida |
| 3 Raccolta | script `collect.py` | ultimi 40 Shorts per canale, esclusi quelli troppo giovani, mediana, multipli |
| 4 Ganci | script `hooks.py` | campione per canale (2 migliori, 1 medio, 1 peggiore) e gancio dai sottotitoli |
| 5 Classificazione | giudizio | per ogni video: forma del gancio, tema e formato. Le categorie emergono dai video: prima Claude descrive liberamente ciascuno (gancio, titolo e anteprima pubblica, in fogli da 20 con `thumbs.py`), poi propone i gruppi, tu li approvi e ogni video va nel suo gruppo; a fine passo un ranking di ogni gruppo per multiplo tipico. I cataloghi (`formulas_catalog.json`, `formats_catalog.json`) servono solo a dare lo stesso nome ai gruppi che si ripetono tra giri; `run.py check 5` lo valida |
| 6 Ranking | script `rank.py` | combinazioni a coppie e ranking aggregato formula + tema + formato (punteggio dagli indici dei tre gruppi, accanto a quante volte e stata provata davvero), caratteristiche misurate; scrive `06-report.md` e lo swipe file |
| 7 Conclusioni e idee | con te | mescola i risultati e propone posizionamento, serie ricorrenti e 10 idee di video concrete, adatte a chi sei e al tempo che hai; scritte in `07-ideas.md` e, in breve, in `07-ideas-whatsapp.txt` da incollare su WhatsApp |

Comandi principali (li usa Claude, ma puoi usarli anche tu): `run.py init --sector "..."`, `status`, `ask N`, `set N chiave=valore`, `summary N`, `confirm N`, `exec N`, `check N`, `reset N`, `catalog`. Elenco completo: `python run.py --help`.

I dati finiscono in `shorts-viral-data/<nicchia>/<anno-mese-giorno>/` (un secondo giro nello stesso giorno va in `<data>-2`) nella cartella in cui lavori e non fanno parte del repo.

## Limiti, detti chiaramente

- **Chi non usa gli hashtag e non è tra i tuoi nomi di partenza resta fuori.** La scoperta dei canali è migliore della ricerca per parole chiave, ma non completa.
- **Le view nelle liste di YouTube sono arrotondate** (es. "1,4 Mln"). Vanno bene per i multipli, non per i conti esatti.
- **Alcuni Shorts non hanno sottotitoli automatici.** In quel caso il gancio è il titolo, e viene segnalato.
- **Multiplo tipico = media geometrica dei multipli del gruppo.** La raccolta prende apposta i video migliori, mediani e peggiori di ogni canale: la mediana si appiattirebbe su 1,0x, la media geometrica usa tutti i video senza farsi trascinare dai pochi a 100x. Serve a confrontare i gruppi, non a prevedere le view.
- **Un campione piccolo dà indicazioni, non prove.** Con meno di circa 30 Shorts e 6 canali lo script lo dice.

## Uso responsabile

La skill **legge soltanto dati pubblici**, con poche decine di canali e una pausa tra una richiesta e l'altra. Non fa login, non pubblica, non mette like, non segue nessuno. Usa yt-dlp, quindi chi la usa è responsabile del rispetto dei [Termini di servizio di YouTube](https://www.youtube.com/t/terms). **Copia la formula, mai il video**: forma del gancio e struttura sì, testo, voce e montaggio altrui no.

## Riconoscimenti

L'idea di classificare in base al multiplo sulla mediana del canale e di costruire uno swipe file viene dalle skill [instagram-agent-skill](https://github.com/Jakeschincariol/instagram-agent-skill) e [youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill) di Jake Schincariol (MIT). Il codice di questo repo è scritto da zero.

## Licenza

MIT
