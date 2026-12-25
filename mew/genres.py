"""Genres, in two levels: a family (Metal) and up to a few styles inside it (Doom Metal, Gothic Metal).

Nothing here touches a music file. Everything is worked out from what the index already holds and is stored in the index:
  1. every value of every track's genre tag is read (files often carry several: "Rock; Metal; Gothic Metal; Doom Metal"),
     spellings are tidied (Goth Rock = Gothic Rock, Dethcore = Deathcore, OST = Soundtrack) and non-genres are dropped
     (Instrumental, 00s, Seattle, I Own This);
  2. the most specific family wins (Metal over its parent Rock) and its styles are kept;
  3. albums without usable tags borrow from the same artist's tagged albums, then from an accepted online lookup;
  4. albums that are plainly classical (composer credits, titles such as "Op. 64: I. Andantino") are marked Classical;
  5. anything set by hand, for an artist or for one album, beats all of the above.
The whole result can be rebuilt at any time, so every step is reversible.
"""
import re, time, json, unicodedata
from collections import Counter, defaultdict
from .db import norm
from . import composers

VERSION = 1          # raise when the vocabulary or the rules change: the index then works its genres out again
NONE = ""
PARENT = {"Metal": "Rock", "Punk & Hardcore": "Rock"}      # a more specific family beats its parent on a tie
WEIGHT = (1.0, 2.0, 3.0)                                    # family word, umbrella style, exact style
SOURCES = {"tags": "From your files' tags", "artist": "Filled in from the same artist's other albums",
           "artist1": "Filled in from the one album by this artist that carries a genre tag", "online": "Looked up online (MusicBrainz)",
           "manual": "Set by you", "guess": "Mewsic's guess from composer credits and track titles", "": "No genre yet"}
SHORT = {"tags": "from your files' tags", "artist": "filled in from the artist's other albums", "artist1": "filled in from the artist's one tagged album",
         "online": "looked up online", "manual": "set by you", "guess": "guessed classical", "": "none yet"}

# One block per family. First line: "= Family | words that mean just the family".
# Then one style per line: "Name | other spellings". "~" marks an umbrella term, shown only when nothing more exact is known.
VOCAB = """
= Metal | metal music | heavy | swedish metal | finnish metal | british metal | norwegian metal | scandinavian metal | german metal | american metal | general heavy metal | melodic metal | classic metal | hard and heavy | female fronted metal | metal rock
~ Heavy Metal | traditional heavy metal | true metal | trad metal | heavymetal
~ Extreme Metal
NWOBHM | new wave of british heavy metal
Death Metal | deathmetal | swedish death metal | florida death metal
Old School Death Metal | osdm | old school death
Melodic Death Metal | melodeath | gothenburg sound | gothernburg sound | gothenburg metal | gothenburg | melodic death
Technical Death Metal | tech death | tech death metal | technical death
Progressive Death Metal
Brutal Death Metal | slam death metal | slam
Blackened Death Metal | black death metal | blackened death | war metal
Death-Doom Metal | death doom | doom death | doom death metal | melodic death doom | melodic death doom metal
Black Metal | norwegian black metal | usbm | raw black metal | true norwegian black metal | second wave black metal | swedish black metal
Melodic Black Metal
Symphonic Black Metal
Atmospheric Black Metal | ambient black metal | cascadian black metal
Depressive Black Metal | dsbm | depressive suicidal black metal | suicidal black metal
Post-Black Metal | blackgaze | post black
Pagan Metal | pagan black metal
Viking Metal
Folk Metal | celtic metal | medieval metal
Doom Metal | doom | traditional doom metal | epic doom metal | epic doom
Funeral Doom Metal | funeral doom
Stoner Metal | stoner doom | stoner doom metal
Sludge Metal | sludge
Drone Metal
Gothic Metal | goth metal | gothic doom metal
Symphonic Metal | operatic metal | symphonic power metal | orchestral metal
Power Metal | epic metal | european power metal | us power metal
Speed Metal
Thrash Metal | thrash | bay area thrash | crossover thrash | teutonic thrash metal | crossover
Groove Metal | post thrash
Progressive Metal | prog metal | djent | technical metal
Avant-Garde Metal | experimental metal | avantgarde metal
Post-Metal | atmospheric sludge metal | atmospheric metal | atmospheric sludge
Alternative Metal | alt metal | funk metal
Nu Metal | numetal | rap metal | nu metalcore
Industrial Metal | neue deutsche harte | ndh | cyber metal
Dark Metal | darkmetal
Glam Metal | hair metal | hairmetal | pop metal | sleaze metal | sleaze rock
Metalcore | mathcore
Melodic Metalcore
Deathcore | dethcore
Grindcore | goregrind | deathgrind | grind
Neoclassical Metal | shred
Christian Metal | unblack metal

= Rock | rock music | mainstream rock | rock pop | general rock | retro rock revival | classic pop and rock | rock and pop | pop and rock
~ Alternative Rock | alternative | alt rock | alternative and indie | alternative and punk | alternative punk | alternative pop rock | alternative en indie | alternative indie rock | modern rock | alternativ | alternative indie | indie alternative
~ Indie Rock | indie | rock inde | independent | indie rock and roll
~ Pop Rock
Hard Rock | hardrock
Classic Rock
Rock and Roll | rock n roll | rocknroll | rock 'n' roll
Rockabilly | psychobilly
Progressive Rock | prog rock | prog | neo prog | neo progressive rock | progressive | symphonic prog | crossover prog
Symphonic Rock
Art Rock | experimental rock | avant rock | avant prog
Psychedelic Rock | psychedelic | neo psychedelia | acid rock | psych rock | psychedelia | psych
Space Rock
Krautrock
Stoner Rock | desert rock
Southern Rock
Blues Rock
Roots Rock | american trad rock | heartland rock | american traditional rock
Folk Rock | celtic rock
Glam Rock | glam
Arena Rock | aor | album oriented rock | stadium rock | melodic rock
Soft Rock | yacht rock
Grunge | rock grunge | seattle sound
Post-Grunge
Gothic Rock | goth rock | goth | gothic | deathrock | death rock
Post-Punk | post punk revival
New Wave
Darkwave | dark wave | coldwave | cold wave | ethereal wave | ethereal | neoclassical darkwave
Shoegaze | shoegazing | nu gaze
Dream Pop
Noise Rock | noise pop
Post-Rock
Math Rock
Garage Rock | garage rock revival
Surf Rock | surf
Britpop
Power Pop
Industrial Rock
Electronic Rock | electrorock | electro rock | synth rock | dance rock
Funk Rock
Rap Rock
Instrumental Rock
Acoustic Rock
Christian Rock
Jam Band | jamband | jam bands | jam rock
Visual Kei | j rock | jrock
Latin Rock | rock en espanol

= Punk & Hardcore | punk | punk rock | punkrock | hardcore | hxc
Hardcore Punk | nyhc | melodic hardcore
Post-Hardcore
Emo | emocore | midwest emo | emo pop
Screamo | skramz
Pop Punk
Skate Punk
Ska Punk | ska core | skacore
Crust Punk | crust | d beat
Anarcho-Punk
Oi! | oi | street punk
Horror Punk
Folk Punk | celtic punk
Garage Punk
Proto-Punk
Electropunk | synth punk | digital hardcore

= Pop | pop music | international pop | top 40 | mainstream pop
Dance-Pop
Europop | euro pop
Indie Pop | pop inde | twee pop
Art Pop | avant pop | experimental pop
Chamber Pop | baroque pop | orchestral pop
Psychedelic Pop | sunshine pop
Alternative Pop | alt pop
Adult Contemporary | soft pop | easy listening | adult alternative
Lounge | space age pop | exotica | cocktail
Teen Pop | bubblegum | boy band
J-Pop | jpop | city pop
K-Pop | kpop
Schlager
Chanson | french pop | variete francaise
Latin Pop

= Electronic | electronic music | edm | electronic dance music | elektronisch | electronique
~ Electro | elektro
~ Dance | club dance | dance music | club/dance
~ Electronica
House | house music | funky house | french house | euro house | left field house | leftfield house | vocal house | chicago house
Deep House
Tech House
Progressive House
Electro House | complextro | big room
Acid House
Tropical House
Techno | wonky techno | detroit techno | hard techno | minimal techno | dub techno | acid techno
Trance | uplifting trance | vocal trance
Progressive Trance
Psytrance | psychedelic trance | goa trance | goa | psy trance
Hardstyle | hardcore techno | gabber | happy hardcore | hard dance
Drum and Bass | dnb | drum n bass | d and b | liquid funk | neurofunk | jungle
Dubstep | brostep | 2 step | uk garage | future garage
Breakbeat | breaks | nu skool breaks
Big Beat
Trip-Hop | trip hop | bristol sound
Downtempo | chillout | chill out | chill | chillwave
IDM | intelligent dance music | braindance
Glitch | glitch hop
Leftfield | abstract | abstract electronic | experimental electronic
Synth-Pop | synthpop | electropop | technopop | electro pop | futurepop | future pop
Synthwave | retrowave | outrun | darksynth | dark synth
Vaporwave
Eurodance | euro dance | italo dance | hi nrg | eurobeat
Italo Disco
Industrial | electro industrial | post industrial | power electronics | aggrotech | dark electro
EBM | electronic body music
Noise | harsh noise | noise music | power noise
Electroclash
Indietronica | indie electronic | folktronica
Alternative Dance | dance punk | new rave
Funktronica
Progressive Electronic | berlin school | kosmische
Chiptune | 8 bit | bitpop
Future Bass | moombahton
Sound Collage | musique concrete | tape music | plunderphonics

= Ambient & New Age
Ambient | ambient music | ambient electronic
Dark Ambient | ritual ambient | black ambient
Drone | drone ambient
Space Ambient | space music
New Age | newage | neoclassical new age | healing | relaxation | meditation | meditative | contemporary instrumental
Dungeon Synth
Field Recordings | nature sounds | field recording

= Hip-Hop | hip hop | hiphop | rap | hip hop music | rap music | hip hop rap | rap hip hop | urban
Gangsta Rap | gangster rap | g funk | west coast hip hop | west coast rap
East Coast Hip Hop | east coast rap | boom bap
Hardcore Hip Hop | hardcore rap | horrorcore
Alternative Hip Hop | abstract hip hop | underground hip hop | conscious hip hop | jazz rap | experimental hip hop
Pop Rap
Trap | drill | cloud rap | southern hip hop | dirty south | crunk
Instrumental Hip Hop | turntablism | lo fi hip hop
Grime | uk hip hop
Ragga Hip Hop | ragga hiphop

= Classical | classical music | klassik | classique | western classical | art music
Baroque | baroque music
Classical Period | classicism | viennese classical
Romantic | romantic era | romanticism | late romantic
Modern Classical | contemporary classical | modern composition | 20th century classical | 21st century classical | avant garde classical | neoclassicism | neoclassical | cinematic classical | post classical | post minimalism | minimalism | neo classical
Early Music | renaissance | medieval music | gregorian chant | gregorian
Opera | operetta
Choral | choir | sacred music | requiem
Chamber Music | string quartet
Orchestral | symphony | symphonic | orchestra | symphonic music | orchestral music
Concerto | keyboard concertos | piano concerto | violin concerto | concertos
Organ | organ music
Impressionism | impressionist

= Soundtrack | soundtracks | ost | original soundtrack | stage and screen | soundtrack music | bande originale
Film Score | score | movie soundtrack | film soundtrack | film soundtracks | film music | movie score | original score | cinematic | motion picture soundtrack | trailer music
Video Game Music | vgm | game soundtrack | video game | video games | game music | video game soundtrack | game
TV Soundtrack | television | series soundtrack | anime | anime soundtrack
Musical | showtunes | show tunes | broadway | musical theatre | musicals | cast recording

= Jazz | jazz music
Bebop | bop | hard bop | post bop
Cool Jazz | west coast jazz | modal jazz
Swing | big band | swing revival | dixieland | trad jazz | ragtime
Vocal Jazz | jazz vocals | jazz vocal
Jazz Fusion | fusion | jazz rock | jazz funk
Free Jazz | avant garde jazz | spiritual jazz
Smooth Jazz
Acid Jazz
Nu Jazz | future jazz | electro swing
Latin Jazz | bossa nova | afro cuban jazz
Gypsy Jazz | jazz manouche
Dark Jazz | doom jazz
Contemporary Jazz | modern jazz

= Blues | blues music
Delta Blues | country blues | acoustic blues
Chicago Blues | electric blues | texas blues | modern blues

= Folk & Country | folk world and country
~ Folk | folk music | traditional folk | trad folk | traditional
~ Country | country music | country and western
Contemporary Folk | indie folk | folk pop | freak folk | psychedelic folk | psych folk | chamber folk | anti folk
Neofolk | dark folk | apocalyptic folk | pagan folk | nordic folk | nordic folk music | neo folk
Celtic | irish folk | celtic folk | irish | scottish folk | celtic music | irish traditional
Medieval | medieval folk | mittelalter
Singer-Songwriter | songwriter
Americana | folk americana | alt country | alternative country
Bluegrass | old time | appalachian
Country Rock
Outlaw Country | honky tonk | classic country | traditional country | western swing
Country Pop | contemporary country | nashville sound

= Soul, Funk & R&B | funk soul | funk and soul
Soul | soul music | northern soul | southern soul | motown | pop soul | neo soul | blue eyed soul
Funk | p funk | synth funk | electro funk | boogie
R&B | rnb | r and b | rhythm and blues | contemporary r and b | alternative r and b | alternative rnb | contemporary rnb
Disco | nu disco
Gospel

= Reggae & Ska
~ Reggae | reggae music
Roots Reggae | roots rock reggae
Dub | dub reggae
Dancehall | ragga | raggamuffin
Ska | two tone | 2 tone | rocksteady
Reggae Pop | reggae fusion | lovers rock

= World | world music | international | ethnic | world fusion | worldbeat | global
Latin | latin music | salsa | cumbia | tango | bachata | merengue | reggaeton | latino
Brazilian | mpb | samba | tropicalia
African | afrobeat | afrobeats | highlife | afropop | desert blues
Flamenco
Fado
Middle Eastern | arabic | arabic music | turkish | persian
Indian | indian classical | hindustani | carnatic | bollywood | raga
Balkan | klezmer | romani

= Spoken & Other
Spoken Word | spoken | speech | poetry | audiobook | audio book | radio play | horspiel | interview | podcast
Comedy | humour | humor | stand up | parody
Children's | childrens | kids | children
Christmas | holiday | xmas | christmas music
Religious | christian | worship | ccm | christian and gospel
"""

# never a genre: descriptions, places, eras, collection notes
IGNORE = """instrumental, ballad, vocal, vocals, acoustic, acoustic music, keyboard, piano, guitar, violin, cello, live, compilation, bonus disc, band,
interlude, intro, silence, mellow, angry, political, mood, experimental, avant garde, american, americain, britannique, british, italian, seattle, swedish,
finnish, norwegian, french, english, german, usa, uk, i own this, itunes, favorite, favorites, favorites, other, unknown, misc, miscellaneous, various,
various artists, general, none, default, genre, music, audio, unclassifiable, seen live, female vocalists, male vocalists, female vocalist, club, power,
tribal, minimal, albums i own, owned, mp3, flac, lossless, remaster, remastered, single, ep, album, cover, covers, best of, greatest hits, beautiful,
awesome, love, epic, dark, melancholy, melancholic, sad, happy, atmospheric, melodic, good, bad, cool, unsorted, n/a, na, tbd, todo"""
# words that give away a family when a term is not in the vocabulary (the last one found in the term decides)
HEADS = [("metal", "Metal"), ("rock", "Rock"), ("punk", "Punk & Hardcore"), ("pop", "Pop"), ("house", "Electronic"), ("techno", "Electronic"), ("trance", "Electronic"),
         ("electro", "Electronic"), ("electronic", "Electronic"), ("synth", "Electronic"), ("dubstep", "Electronic"), ("ambient", "Ambient & New Age"), ("hop", "Hip-Hop"),
         ("rap", "Hip-Hop"), ("jazz", "Jazz"), ("blues", "Blues"), ("folk", "Folk & Country"), ("country", "Folk & Country"), ("soul", "Soul, Funk & R&B"),
         ("funk", "Soul, Funk & R&B"), ("disco", "Soul, Funk & R&B"), ("reggae", "Reggae & Ska"), ("ska", "Reggae & Ska"), ("classical", "Classical"),
         ("baroque", "Classical"), ("opera", "Classical"), ("soundtrack", "Soundtrack"), ("score", "Soundtrack")]
# only a term ending in one of these may become a style of its own ("Atmospheric Sludge Metal")
STYLE_HEADS = {"metal", "rock", "punk", "pop", "house", "techno", "trance", "jazz", "blues", "folk", "country", "soul", "funk", "reggae", "ska", "rap", "core", "wave", "gaze"}
_PREFIX_HEADS = {"metal", "electro", "synth", "techno", "classical"}      # these also count at the start of a longer word
_SMALL = {"and", "of", "the", "n", "en", "in"}


def squeeze(s):
    """Spelling-proof key: 'Synth-Pop', 'synth pop' and 'Synthpop' are the same term."""
    s = unicodedata.normalize("NFKD", (s or "").casefold().replace("&", " and "))
    return "".join(c for c in s if c.isalnum())


def _words(s):
    s = unicodedata.normalize("NFKD", (s or "").casefold().replace("&", " and "))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).split()


FAMILIES = []            # in display order
STYLES = {}              # style name -> (family, level)
_ALIAS = {}              # squeezed spelling -> (family, style or None, level)
_IGNORE = {squeeze(w) for w in IGNORE.replace("\n", " ").split(",")} - {""}


def _load():
    fam = None
    for line in VOCAB.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("="):
            parts = [p.strip() for p in line[1:].split("|")]
            fam = parts[0]
            FAMILIES.append(fam)
            for p in parts:
                _ALIAS.setdefault(squeeze(p), (fam, None, 0))
            continue
        level = 2
        if line.startswith("~"):
            level, line = 1, line[1:]
        parts = [p.strip() for p in line.split("|")]
        STYLES[parts[0]] = (fam, level)
        for p in parts:
            key = squeeze(p)
            if key in _ALIAS and _ALIAS[key][1] not in (None, parts[0]):
                raise ValueError(f"genre vocabulary: '{p}' is listed under both {_ALIAS[key][1]} and {parts[0]}")
            _ALIAS[key] = (fam, parts[0], level)


_load()
# plain family words that the generic rules above would otherwise miss or get wrong
for _k, _f in (("rock", "Rock"), ("metal", "Metal"), ("pop", "Pop"), ("electronic", "Electronic"), ("classical", "Classical"), ("jazz", "Jazz"), ("blues", "Blues"),
               ("soundtrack", "Soundtrack"), ("world", "World"), ("hiphop", "Hip-Hop")):
    _ALIAS[_k] = (_f, None, 0)
_IGNORE -= set(_ALIAS)


def families():
    return list(FAMILIES)


def styles_of(family):
    """Vocabulary styles of one family, umbrella terms last."""
    return [s for s, (f, lvl) in STYLES.items() if f == family and lvl == 2] + [s for s, (f, lvl) in STYLES.items() if f == family and lvl == 1]


def family_of(style):
    hit = _ALIAS.get(squeeze(style))
    return hit[0] if hit else None


def _title(words):
    return " ".join(w if w in _SMALL and i else w.capitalize() for i, w in enumerate(words))


_cache = {}


def classify(term):
    """One term from a genre tag -> list of (family, style or None, level). Unknown or non-genre terms give []."""
    raw = (term or "").strip()
    if raw in _cache:
        return _cache[raw]
    out = _cache[raw] = _classify(raw)
    return out


def _lookup(text):
    key = squeeze(text)
    if not key or key in _IGNORE or re.fullmatch(r"\d{2,4}s?", key):
        return []
    hit = _ALIAS.get(key)
    if hit:
        return [hit]
    if key.endswith("music") and len(key) > 7:
        hit = _ALIAS.get(key[:-5])
        if hit:
            return [hit]
    return None


def _classify(raw):
    low = raw.casefold().strip()
    if not low:
        return []
    if low in ("pop/rock", "pop / rock", "rock/pop"):       # a catch-all label, not the Pop Rock style
        return [("Rock", None, 0)]
    hit = _lookup(raw)
    if hit is not None:
        return hit
    # several terms in one: "Hip-Hop/Rap", "Pop, Rock, Metal", "Rock_1980_heavy Metal", "Speed/Thrash Metal"
    parts = [p.strip() for p in re.split(r"\s*[/,_|;]\s*|\s+-\s+", raw) if p.strip()]
    if len(parts) > 1:
        out = []
        tail = _words(parts[-1])
        for i, p in enumerate(parts):
            got = _lookup(p)
            if got is None and i < len(parts) - 1 and len(tail) >= 2 and len(_words(p)) == 1:
                got = _lookup(p + " " + tail[-1])           # "Speed/Thrash Metal": Speed borrows Metal
            if got is None:
                got = _open(p)
            out += [g for g in got if g not in out]
        return out
    return _open(raw)


def _open(raw):
    """A term the vocabulary does not list: place it by its words."""
    words = _words(raw)
    if not words or len(words) > 6:
        return []
    key = "".join(words)
    if key in _IGNORE:
        return []
    head = words[-1]
    out = []
    if len(words) >= 3:            # "Symphonic Gothic Metal" -> Symphonic Metal and Gothic Metal; "Progressive Deathcore" -> Deathcore
        for w in words[:-1]:
            hit = _ALIAS.get(w + head)
            if hit and hit[1] and hit not in out:
                out.append(hit)
    for n in range(len(words) - 1, 0, -1):                  # a known style at the end: "Alternative Death Metal" -> Death Metal
        hit = _ALIAS.get("".join(words[-n:]))
        if hit and hit[1]:
            if not out:
                out.append(hit)
            break
    if out:
        return out
    fam = None
    for w in words:
        for h, f in HEADS:
            if w == h or (h in _PREFIX_HEADS and w.startswith(h)):
                fam = f
    if not fam:
        return []
    clean = all(w.isalpha() for w in words)
    if clean and 2 <= len(words) <= 4 and (head in STYLE_HEADS or any(head.endswith(h) for h in ("core", "wave", "gaze"))):
        return [(fam, _title(words), 2)]
    return [(fam, None, 0)]


def terms(genre_text):
    """The separate terms of one track's genre tag."""
    return [t.strip() for t in (genre_text or "").split(";") if t.strip()]


def from_counts(counts, relative="sum"):
    """counts: {a track's genre tag: how many tracks carry it} -> (family, [styles]) or None.
    relative="max" is for a list of terms with votes (an online lookup): each term is weighed against the most voted one."""
    total = float(sum(counts.values()) if relative == "sum" else max(counts.values(), default=0)) or 1.0
    general, exact, first, sty = defaultdict(float), defaultdict(float), {}, {}
    idx = 0
    for text, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        seen = set()
        for term in terms(text):
            for f, s, lvl in classify(term):
                if (f, s) in seen:
                    continue
                seen.add((f, s))
                share = n / total
                (exact if s else general)[f] += WEIGHT[lvl] * share
                first.setdefault(f, idx)
                if s:
                    cur = sty.setdefault((f, s), [0.0, lvl, idx])
                    cur[0] += share
                idx += 1
    if not first:
        return None
    # "Industrial" beside "Industrial Metal", "Folk" beside "Folk Metal": the plain word is the looser way of saying the
    # same thing, so it does not pull the album into its own family
    for (f, s) in list(sty):
        words = s.split()
        if len(words) >= 2:
            base = " ".join(words[:-1])
            bf = STYLES.get(base, (None,))[0]
            if bf and bf != f and (bf, base) in sty:
                share, lvl, _i = sty.pop((bf, base))
                exact[bf] -= WEIGHT[lvl] * share
    fams = list(first)
    score = {f: general[f] + exact[f] for f in fams}
    best = max(score.values())
    top = [f for f in fams if score[f] >= best - 1e-6]
    if len(top) > 1:                      # "Rock; Metal" and nothing more: the narrower of the two
        top = [f for f in top if PARENT.get(f) in top] or top
    family = min(top, key=lambda f: first[f])
    # a family beats its parent whenever it is named at least as exactly: every metal album is also tagged Rock
    for child in sorted(fams, key=lambda f: -exact[f]):
        if PARENT.get(child) == family and exact[child] > 1e-6 and exact[child] >= exact[family] - 1e-6:
            family = child
            break
    mine = [(s, v) for (f, s), v in sty.items() if f == family and v[0] >= (0.25 if relative == "sum" else 0.34)]
    strict = sorted([x for x in mine if x[1][1] == 2], key=lambda x: (-x[1][0], x[1][2]))
    broad = sorted([x for x in mine if x[1][1] == 1], key=lambda x: (-x[1][0], x[1][2]))
    return family, ([s for s, _ in strict][:5] or [s for s, _ in broad][:2])


def join(styles):
    return "; ".join(styles)


def split(styles):
    return [s for s in (styles or "").split("; ") if s]


def label(family, styles, n=3):
    """What is shown: 'Metal · Gothic Metal, Doom Metal'."""
    st = split(styles) if isinstance(styles, str) else list(styles or ())
    return (family + (" · " + ", ".join(st[:n]) if st else "")) if family else ""


def artist_key(name):
    k = norm(name)
    return "" if k in ("", "various artists", "various", "va", "unknown artist", "unknown", "soundtrack", "ost") else k


# ---------------------------------------------------------------- "plainly classical"
_STRONG = re.compile(r"\b(op\.?\s*\d|opus\s*\d|bwv\s*\d|k\.?\s?\d{2,}|kv\s*\d|hob\.|woo\s*\d|rv\s?\d|d\.?\s?\d{3}|s\.\s?\d+|l\.\s?\d+)\b"
                     r"|\bin [a-g](?:[- ]?(?:flat|sharp)|b|#)? (?:major|minor)\b|:\s*(?:[ivx]+\.|no\.?\s*\d)", re.I)
_FORM = re.compile(r"\b(sonat[ae]|symphon(?:y|ie)|concerto|pr[eé]ludes?|fugue|nocturnes?|[ée]tudes?|mazurkas?|polonaise|ballade|scherzo|valse|variations?|quartet|requiem"
                   r"|partita|toccata|impromptus?|rhapsod(?:y|ie)|barcarolle|bagatelles?|intermezzo|fantasi[ae]|cantata|sonatina|berceuse|capriccio|rondo|menuet|minuet"
                   r"|gavotte|sarabande|allemande|courante|gigue|lieder|transcription|andante|allegro|adagio|largo|presto|vivace|moderato|allegretto|lento)\b", re.I)


def work_like(title):
    """2 = carries an opus or catalog number, a key, or a numbered movement; 1 = names a classical form or tempo; 0 = neither."""
    return 2 if _STRONG.search(title or "") else (1 if _FORM.search(title or "") else 0)


def looks_classical(tracks):
    """tracks: dicts with title, artist, composer. True when most of the album reads like classical music: a composer is
    credited and either is one of the well-known ones or the title reads like a work ("Op. 64: I. Andantino")."""
    n = len(tracks)
    by_composer = strong = 0
    for t in tracks:
        w = work_like(t.get("title"))
        if t.get("composer") and (w or composers.has_known(t["composer"])):
            by_composer += 1
        if w == 2:
            strong += 1
    return by_composer >= max(2, 0.6 * n) or strong >= max(3, 0.7 * n)


def eras(tracks):
    """Period styles for a classical album, from who wrote it: ['Romantic'] or ['Baroque', 'Classical Period'] or []."""
    seen, n = Counter(), 0
    for t in tracks:
        cr = composers.credits(t) or [(p.key, p.name, p.era) for p in composers.known_in(t.get("artist"))]
        e = {c[2] for c in cr if c[2]}
        if e:
            n += 1
            seen.update(e)
    if n < max(2, 0.5 * len(tracks)):
        return []
    return [e for e, c in seen.most_common(2) if c / n >= 0.4]


# ---------------------------------------------------------------- the index
def compute(db):
    """Work out family, styles and source for every album. Returns {album id: (family, styles text, source)}."""
    albums = db.q("SELECT id, key, artist, family, styles, gsrc FROM albums")
    tag_counts = defaultdict(dict)
    for r in db.q("SELECT album_id, genre, COUNT(*) AS n FROM tracks WHERE genre<>'' AND album_id IS NOT NULL GROUP BY album_id, genre"):
        tag_counts[r["album_id"]][r["genre"]] = r["n"]
    by_tags = {a["id"]: from_counts(tag_counts[a["id"]]) if a["id"] in tag_counts else None for a in albums}
    by_album = {r["key"]: r for r in db.q("SELECT * FROM album_genre")}
    by_artist = {r["akey"]: r for r in db.q("SELECT * FROM artist_genre")}
    # what each artist's own tagged albums say
    per_artist, n_albums = defaultdict(list), Counter()
    for a in albums:
        k = artist_key(a["artist"])
        if k:
            n_albums[k] += 1
            if by_tags[a["id"]]:
                per_artist[k].append(by_tags[a["id"]])
    fill = {}
    for k, got in per_artist.items():
        fams = Counter(f for f, _s in got)
        family, n = fams.most_common(1)[0]
        if n / len(got) < 0.6:
            continue                                  # the artist's albums disagree: better no guess than a wrong one
        mine = [s for f, s in got if f == family]
        cnt, order = Counter(), {}
        for sts in mine:
            for s in sts:
                cnt[s] += 1
                order.setdefault(s, len(order))
        keep = [s for s, c in sorted(cnt.items(), key=lambda kv: (-kv[1], order[kv[0]])) if c / len(mine) >= 0.4][:3]
        # one tagged album speaking for three or more is thin evidence: it is marked, and an online lookup may improve on it
        fill[k] = (family, keep, "artist1" if len(got) == 1 and n_albums[k] >= 3 else "artist")
    out, open_ids = {}, []
    for a in albums:
        aid, k = a["id"], artist_key(a["artist"])
        m = by_album.get(a["key"])
        if m and m["src"] == "manual":
            out[aid] = (m["family"], m["styles"] or "", "manual"); continue
        ar = by_artist.get(k) if k else None
        if ar and ar["src"] == "manual":
            out[aid] = (ar["family"], ar["styles"] or "", "manual"); continue
        t = by_tags[aid]
        if t and t[1]:
            out[aid] = (t[0], join(t[1]), "tags"); continue
        layers = []                 # best first: a lookup accepted for this album, one accepted for the artist, the artist's other albums
        if m:
            layers.append((m["family"], split(m["styles"]), "online"))
        if ar:
            layers.append((ar["family"], split(ar["styles"]), "online"))
        if k in fill:
            layers.append(fill[k])
        if t:       # the tags name only a family
            # a lookup you accepted says more than that one word, and you said yes to it; the artist's other albums lend
            # their styles only when they agree with the tag (Rock in the tag and Metal on the other albums counts as agreeing)
            pick = next((L for L in layers if L[2] == "online"), None) or \
                next((L for L in layers if L[1] and (L[0] == t[0] or PARENT.get(L[0]) == t[0])), None)
            out[aid] = (pick[0], join(pick[1]), pick[2]) if pick else (t[0], "", "tags")
            continue
        if layers:
            out[aid] = (layers[0][0], join(layers[0][1]), layers[0][2]); continue
        out[aid] = (NONE, "", "")
        open_ids.append(aid)
    want = set(open_ids) | {aid for aid, (f, s, _src) in out.items() if f == "Classical" and not s}
    if want:
        tracks = defaultdict(list)
        for r in db.q("SELECT album_id, title, artist, composer FROM tracks WHERE album_id IS NOT NULL"):
            if r["album_id"] in want:
                tracks[r["album_id"]].append(r)
        for aid in open_ids:
            if aid in tracks and looks_classical(tracks[aid]):
                out[aid] = ("Classical", "", "guess")
        for aid in want:
            f, s, src = out[aid]
            if f == "Classical" and not s and aid in tracks:
                e = eras(tracks[aid])
                if e:
                    out[aid] = (f, join(e), src)
    return out


def apply(db):
    """Bring every album's genre up to date. Returns how many albums changed."""
    t0 = time.time()
    with db.lock:
        new = compute(db)
        old = {r["id"]: (r["family"] or "", r["styles"] or "", r["gsrc"] or "") for r in db.q("SELECT id, family, styles, gsrc FROM albums")}
        rows = [(f, s, src, (split(s)[0] if s else f), aid) for aid, (f, s, src) in new.items() if old.get(aid) != (f, s, src)]
        if rows:
            db.many("UPDATE albums SET family=?, styles=?, gsrc=?, genre=? WHERE id=?", rows)
        db.set_meta("genres_ver", VERSION)
    if rows:
        print(f"genres: {len(rows)} albums updated in {time.time() - t0:.2f} s")
    return len(rows)


def needs_apply(db):
    return db.meta("genres_ver") != VERSION


# ---------------------------------------------------------------- changes made by hand
def set_artist(db, name, family, styles):
    k = artist_key(name)
    if not k:
        return False
    db.x("INSERT OR REPLACE INTO artist_genre(akey, name, family, styles, src, updated) VALUES(?,?,?,?,?,?)", (k, name, family, join(styles), "manual", time.time()))
    return True


def clear_artist(db, name):
    db.x("DELETE FROM artist_genre WHERE akey=?", (artist_key(name),))


def set_album(db, album, family, styles):
    db.x("INSERT OR REPLACE INTO album_genre(key, family, styles, src, updated) VALUES(?,?,?,?,?)", (album["key"], family, join(styles), "manual", time.time()))


def clear_album(db, album):
    db.x("DELETE FROM album_genre WHERE key=?", (album["key"],))


def manual_for(db, album):
    """The hand-made setting that applies to this album, if any: ('album' | 'artist', family, styles)."""
    m = db.q1("SELECT * FROM album_genre WHERE key=? AND src='manual'", (album["key"],))
    if m:
        return "album", m["family"], split(m["styles"])
    k = artist_key(album["artist"])
    a = db.q1("SELECT * FROM artist_genre WHERE akey=? AND src='manual'", (k,)) if k else None
    return ("artist", a["family"], split(a["styles"])) if a else None


def open_artists(db):
    """Artists that still have albums without a genre: [{name, key, albums: [titles], n}], biggest first."""
    out = {}
    for a in db.q("SELECT artist, title FROM albums WHERE family='' ORDER BY year"):
        k = artist_key(a["artist"])
        if not k:
            continue
        out.setdefault(k, {"key": k, "name": a["artist"], "albums": []})["albums"].append(a["title"])
    for o in out.values():
        o["n"] = len(o["albums"])
    return sorted(out.values(), key=lambda o: (-o["n"], o["name"].casefold()))


def parse_styles(text, family):
    """Styles typed by hand ('doom metal, gothic') -> proper names; unknown ones are kept as typed, in title case."""
    out = []
    for part in re.split(r"[;,]", text or ""):
        part = part.strip()
        if not part:
            continue
        hit = _ALIAS.get(squeeze(part))
        name = hit[1] if hit and hit[1] else _title(part.split())
        if name and name not in out:
            out.append(name)
    return out[:5]


# ---------------------------------------------------------------- online lookups (the fetching itself is in genrelookup.py)
def lookup_candidates(db, again=False):
    """Artists an online lookup could help: albums with no genre, a genre resting on one tagged album, or a family without styles.
    again=True also lists artists that were looked up before. [{key, name, albums: [(album key, title)], why, now}]"""
    done = set() if again else {r["akey"] for r in db.q("SELECT akey FROM genre_lookup WHERE state IN ('found', 'none')")}
    late = {r["akey"]: r["fetched"] or 0 for r in db.q("SELECT akey, fetched FROM genre_lookup WHERE state='error'")}         # MusicBrainz was too busy for these last time
    manual = {r["akey"] for r in db.q("SELECT akey FROM artist_genre WHERE src='manual'")}
    out = {}
    for a in db.q("SELECT key, artist, title, family, styles, gsrc FROM albums ORDER BY year"):
        k = artist_key(a["artist"])
        if not k or k in done or k in manual:
            continue
        o = out.setdefault(k, {"key": k, "name": a["artist"], "albums": [], "why": set(), "now": Counter()})
        o["albums"].append((a["key"], a["title"]))
        if not a["family"]:
            o["why"].add("none")
        elif a["gsrc"] == "artist1":
            o["why"].add("thin")
        elif not a["styles"] and a["family"] not in ("Classical", "Soundtrack") and a["gsrc"] != "manual":
            o["why"].add("nostyle")
        if a["family"]:
            o["now"][label(a["family"], a["styles"])] += 1
    res = []
    for o in out.values():
        if o["why"]:
            o["now"] = o["now"].most_common(1)[0][0] if o["now"] else ""
            o["late"] = late.get(o["key"], 0)            # when it was refused, 0 for never
            res.append(o)
    return sorted(res, key=lambda o: (not o["late"], -len(o["albums"]), o["name"].casefold()))


def store_lookup(db, key, name, r):
    """Keep one lookup result (see genrelookup.lookup_artist for its shape). Nothing changes any album until it is accepted."""
    db.x("INSERT OR REPLACE INTO genre_lookup(akey, name, state, sure, decided, mbid, mb_name, note, family, styles, tags, albums, fetched) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (key, name, r.get("state", "error"), 1 if r.get("sure") else 0, "", r.get("mbid"), r.get("mb_name"), r.get("note"), r.get("family") or "", join(r.get("styles") or []),
          r.get("tags") or "", json.dumps(r.get("albums") or {}), time.time()))


def pending(db):
    """Lookup results waiting for a yes or no, surest first."""
    rows = db.q("SELECT * FROM genre_lookup WHERE state='found' AND decided='' ORDER BY sure DESC, name COLLATE NOCASE")
    for r in rows:
        r["albums"] = json.loads(r["albums"] or "{}")
    return rows


def decide(db, keys, accept):
    """Accept or turn down lookup results. Accepted ones become the artist's genre (and, where the lookup found a genre for
    one particular album of yours, that album's). Run apply() afterwards."""
    now = time.time()
    for k in keys:
        r = db.q1("SELECT * FROM genre_lookup WHERE akey=?", (k,))
        if not r:
            continue
        if accept:
            if r["family"]:
                db.x("INSERT INTO artist_genre(akey, name, family, styles, src, updated) VALUES(?,?,?,?,?,?) "
                     "ON CONFLICT(akey) DO UPDATE SET family=excluded.family, styles=excluded.styles, updated=excluded.updated WHERE artist_genre.src<>'manual'",
                     (k, r["name"], r["family"], r["styles"] or "", "online", now))
            for akey, (fam, sts) in json.loads(r["albums"] or "{}").items():
                db.x("INSERT INTO album_genre(key, family, styles, src, updated) VALUES(?,?,?,?,?) "
                     "ON CONFLICT(key) DO UPDATE SET family=excluded.family, styles=excluded.styles, updated=excluded.updated WHERE album_genre.src<>'manual'",
                     (akey, fam, join(sts), "online", now))
        db.x("UPDATE genre_lookup SET decided=? WHERE akey=?", ("accepted" if accept else "rejected", k))


def forget_lookups(db, only_misses=True):
    """Let artists be looked up again: the ones that were not found (default), or all of them."""
    db.x("DELETE FROM genre_lookup" + (" WHERE state<>'found' OR decided='rejected'" if only_misses else ""))


def lookup_minutes(n):
    """About how long n artists take: a little over two requests each, one a second."""
    return max(1, round(n * 2.3 * 1.1 / 60))


def lookup_counts(db):
    c = {r["k"]: r["n"] for r in db.q("SELECT state || ':' || decided AS k, COUNT(*) AS n FROM genre_lookup GROUP BY 1")}
    return {"waiting": c.get("found:", 0), "accepted": c.get("found:accepted", 0), "rejected": c.get("found:rejected", 0),
            "unknown": sum(v for k, v in c.items() if k.startswith("none")), "failed": sum(v for k, v in c.items() if k.startswith("error"))}


# ---- choosing several genres at once
PICK_MAX = 21        # so many to include and so many to leave out
SPECIAL = [("x:none", "No genre yet"), ("x:guess", "Guessed classical"), ("x:artist", "Filled in from the artist")]


def pick_name(key):
    """What a pick is called: 'f:Metal' Metal, 's:Metal/Doom Metal' Doom Metal, 'x:none' No genre yet."""
    if key.startswith("s:"):
        return key.partition("/")[2]
    return dict(SPECIAL).get(key) or key[2:]


def describe(inc, exc, most=3):
    """'Metal, Doom Metal and 4 more, without Classical'; '' when nothing is chosen."""
    def names(keys):
        n = [pick_name(k) for k in keys]
        return ", ".join(n[:most]) + (f" and {len(n) - most} more" if len(n) > most else "")
    out = names(inc) if inc else ("everything" if exc else "")
    return out + (f"{',' if inc else ''} without {names(exc)}" if exc else "")


def clean_picks(pair):
    """A stored choice, checked: two lists of known kinds of picks, no repeats, none in both, neither too long."""
    try:
        inc, exc = ([k for k in dict.fromkeys(x) if isinstance(k, str) and k[:2] in ("f:", "s:", "x:")] for x in pair)
    except Exception:
        return [], []
    return inc[:PICK_MAX], [k for k in exc if k not in inc][:PICK_MAX]
