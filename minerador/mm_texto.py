# -*- coding: utf-8 -*-
"""
Base de conhecimento do agente do Minerador Meta Ads (sem API, 100% local).

- Taxonomia de SUBNICHOS de saude e beleza (termos de busca em ingles e espanhol dos EUA)
- Lexico de TECNOLOGIAS, PRODUTOS (substantivos), DORES e ARGUMENTOS publicitarios
- Filtro de SEGMENTO (exclusoes obrigatorias) com lista de itens FUNCIONAIS que nao sao "roupa"
- Extracao de palavras-chave de textos (anuncios, catalogos, lancamentos) e traducao EN -> ES
- Deteccao de idioma, gancho, dor e argumento de um criativo
- Notas regulatorias para dispositivos (nao presume eficacia clinica)
"""
import re
import unicodedata

# --------------------------------------------------------------------------
# Subnichos: nome -> termos de busca (en / es). A lista e o PONTO DE PARTIDA;
# o agente acrescenta subnichos e termos descobertos no banco de palavras-chave.
# --------------------------------------------------------------------------
SUBNICHOS = {
    "Ortopedia - cervical": {
        "en": ["neck pain relief", "neck stretcher", "cervical traction device", "neck massager", "posture corrector"],
        "es": ["dolor de cuello", "masajeador de cuello", "corrector de postura"]},
    "Ortopedia - lombar": {
        "en": ["lower back pain relief", "back stretcher", "lumbar support belt", "sciatica relief", "back decompression"],
        "es": ["dolor de espalda baja", "alivio de ciatica", "faja lumbar"]},
    "Ortopedia - joelho": {
        "en": ["knee pain relief", "knee brace", "knee massager", "red light knee", "knee compression sleeve"],
        "es": ["dolor de rodilla", "rodillera", "masajeador de rodilla"]},
    "Ortopedia - ombro": {
        "en": ["shoulder pain relief", "frozen shoulder", "shoulder brace", "shoulder massager"],
        "es": ["dolor de hombro", "hombro congelado"]},
    "Ortopedia - quadril": {
        "en": ["hip pain relief", "hip brace", "si joint belt"],
        "es": ["dolor de cadera"]},
    "Ortopedia - maos, punhos e dedos": {
        "en": ["carpal tunnel relief", "wrist brace", "hand massager", "trigger finger splint", "arthritis gloves",
               "hand pain relief"],
        "es": ["tunel carpiano", "dolor de manos", "masajeador de manos", "artritis en las manos"]},
    "Articulacoes, rigidez e mobilidade": {
        "en": ["joint pain relief", "muscle stiffness", "mobility tool", "arthritis pain relief device",
               "muscle recovery device"],
        "es": ["dolor de articulaciones", "rigidez muscular", "artritis alivio"]},
    "Circulacao e pernas": {
        "en": ["tired legs", "swollen legs", "leg swelling", "compression socks", "compression boots",
               "leg massager", "poor circulation", "varicose veins", "lymphatic drainage"],
        "es": ["piernas cansadas", "piernas hinchadas", "medias de compresion", "masajeador de piernas",
               "mala circulacion", "varices"]},
    "Pes e podologia": {
        "en": ["nail fungus", "toenail fungus", "plantar fasciitis", "bunion corrector", "cracked heels",
               "foot pain relief", "ems foot massager", "foot massager", "neuropathy feet", "ingrown toenail"],
        "es": ["hongos en las unas", "fascitis plantar", "juanetes", "talones agrietados", "dolor de pies",
               "masajeador de pies", "neuropatia pies"]},
    "Sono e respiracao": {
        "en": ["snoring solution", "anti snoring device", "mouth tape", "nasal dilator", "teeth grinding",
               "sleep apnea device", "jaw pain", "sleep headphones"],
        "es": ["ronquidos", "dejar de roncar", "bruxismo", "rechinar los dientes", "respirar por la nariz"]},
    "Fisioterapia e reabilitacao": {
        "en": ["tens unit", "ems device", "muscle stimulator", "red light therapy", "infrared therapy",
               "heating pad", "cold therapy", "cryotherapy", "vibration plate", "massage gun", "pemf device",
               "air compression massager", "wearable heat"],
        "es": ["terapia de luz roja", "electroestimulador", "almohadilla termica", "pistola de masaje",
               "terapia infrarroja"]},
    "Skincare e dermatologia": {
        "en": ["acne patches", "pimple patch", "microneedle patch", "blackhead remover", "dark spots",
               "hyperpigmentation", "wrinkles", "sagging skin", "large pores", "acne scars", "stretch marks",
               "pdrn serum", "copper peptide", "peptide serum", "salmon dna", "exosome serum", "collagen mask",
               "led face mask", "skin tightening"],
        "es": ["parches para el acne", "manchas oscuras", "arrugas", "piel flacida", "poros abiertos",
               "cicatrices de acne", "estrias", "mascarilla led", "colageno facial"]},
    "Estetica facial e corporal": {
        "en": ["double chin", "under eye bags", "dark circles", "cellulite", "microcurrent device",
               "face lifting device", "serum applicator", "gua sha", "radiofrequency face", "body sculpting device",
               "jawline"],
        "es": ["papada", "bolsas en los ojos", "ojeras", "celulitis", "microcorriente facial", "lifting facial"]},
    "Saude capilar": {
        "en": ["hair loss", "thinning hair", "scalp massager", "hair growth device", "red light hair",
               "laser cap", "scalp care", "hair serum applicator"],
        "es": ["caida del cabello", "cabello delgado", "masajeador de cuero cabelludo", "crecimiento del cabello"]},
    "Saude bucal": {
        "en": ["teeth whitening", "sensitive teeth", "night guard", "water flosser", "gum health device",
               "jaw exerciser", "oral care device"],
        "es": ["blanqueamiento dental", "dientes sensibles", "protector bucal", "irrigador dental"]},
}

# --------------------------------------------------------------------------
# Tecnologias (rotulo -> regex). A ordem importa: mais especifico primeiro.
# --------------------------------------------------------------------------
TECNOLOGIAS = [
    ("Luz vermelha / LED", r"red[- ]?light|luz roja|led (?:face |light )?(?:mask|therapy)|photon|fototerap|phototherap|blue light|light therapy"),
    ("Infravermelho", r"near[- ]?infrared|infrared|infrarroj|nir\b"),
    ("Laser", r"\blaser\b|\blllt\b"),
    ("EMS", r"\bems\b|electrical muscle|muscle stimulat|electroestimul"),
    ("TENS", r"\btens\b|nerve stimulat"),
    ("Microcorrente", r"micro-?current|microcorrient"),
    ("Radiofrequencia", r"radio ?frequency|\brf\b|radiofrecuen"),
    ("Ultrassom", r"ultrasonic|ultrasound|ultrasonido"),
    ("Ionico / galvanico", r"\bion(?:ic)?\b|galvanic|iontophor"),
    ("Compressao pneumatica", r"pneumatic|air compression|air pressure|compresion de aire"),
    ("Compressao", r"compression|compresi[oó]n"),
    ("Aquecimento", r"\bheat(?:ed|ing)?\b|warm(?:ing)?\b|calor|termic"),
    ("Crioterapia / frio", r"cryo|cold therapy|\bice\b|cooling|fr[ií]o"),
    ("Vibracao / percussao", r"vibrat|percussion|vibraci"),
    ("PEMF / magnetico", r"pemf|magnetic|magnet"),
    ("Ventosa / vacuo", r"cupping|vacuum|ventosa"),
    ("Microagulhas", r"micro-?needle|microagu|dissolving needle"),
    ("Hidrocoloide", r"hydrocolloid|hidrocoloide"),
    ("PDRN / DNA de salmao", r"pdrn|salmon dna|polynucleotide"),
    ("Peptideo de cobre", r"copper peptide|ghk-?cu|p[eé]ptido de cobre"),
    ("Peptideos", r"peptide|p[eé]ptido"),
    ("Exossomos", r"exosome"),
    ("Colageno", r"collagen|col[aá]geno"),
    ("Retinoide", r"retinal\b|retinol|bakuchiol"),
    ("Niacinamida / acidos", r"niacinamide|salicylic|glycolic|azelaic|tranexamic|kojic"),
    ("Grafeno", r"graphene"),
    ("Aparelho inteligente / app", r"\bsmart\b|bluetooth|app[- ]controlled|with app"),
]
_TEC_RX = [(n, re.compile(r, re.I)) for n, r in TECNOLOGIAS]

# Substantivos de produto fisico (para montar palavras-chave e agrupar produtos)
PRODUTOS = [
    "massage gun", "massager", "massage", "brace", "support", "sleeve", "corrector", "stretcher", "traction",
    "patches", "patch", "mask", "wand", "device", "pad", "belt", "wrap", "boots", "socks", "stockings", "insoles",
    "insole", "orthotics", "splint", "guard", "strips", "tape", "cap", "helmet", "comb", "brush", "applicator",
    "roller", "gua sha", "scraper", "mat", "cushion", "pen", "serum", "cream", "gel", "ampoule", "essence",
    "toner", "cleanser", "balm", "spray", "lamp", "panel", "machine", "trainer", "exerciser", "toothbrush",
    "flosser", "whitening kit", "separator", "corrector", "dilator", "clip", "band", "gloves", "glove", "slippers",
    "shaper", "lifter", "remover", "trimmer", "file", "kit", "headband", "earplugs", "headphones", "pillowcase",
    "vest", "pants", "plate", "ball", "gun", "light", "stick", "oil",
]
_PROD_RX = re.compile(r"\b(" + "|".join(sorted({re.escape(p) for p in PRODUTOS}, key=len, reverse=True)) + r")(?:e?s)?\b", re.I)

PARTES_CORPO = ["neck", "back", "lower back", "lumbar", "knee", "shoulder", "hip", "hand", "wrist", "finger",
                "foot", "feet", "toe", "toenail", "nail", "heel", "ankle", "leg", "calf", "face", "eye", "under eye",
                "chin", "jaw", "jawline", "scalp", "hair", "teeth", "gum", "nose", "lip", "body", "belly", "arm",
                "thigh", "elbow", "spine", "posture", "skin", "head", "temple", "breast", "butt", "pelvic"]

# Dores / necessidades (en/es) -> rotulo em portugues
DORES = [
    ("Dor cervical", r"neck pain|stiff neck|dolor de cuello|text neck|cervical"),
    ("Dor lombar / ciatica", r"back pain|lower back|sciatica|ci[aá]tica|dolor de espalda|herniated|lumbar"),
    ("Dor no joelho", r"knee pain|dolor de rodilla|meniscus|knee"),
    ("Dor no ombro", r"shoulder pain|frozen shoulder|rotator cuff|dolor de hombro"),
    ("Dor no quadril", r"hip pain|dolor de cadera"),
    ("Maos / punhos / tunel do carpo", r"carpal tunnel|wrist pain|trigger finger|hand pain|arthritis in (?:my |your )?hands|t[uú]nel carpiano"),
    ("Articulacoes / artrite", r"joint pain|arthritis|artritis|stiff joints|dolor articular"),
    ("Rigidez / recuperacao muscular", r"sore muscles|muscle (?:pain|tension|recovery|knots)|stiffness|rigidez"),
    ("Pernas cansadas / inchaco", r"tired legs|swollen|swelling|edema|piernas cansadas|hinchaz|heavy legs"),
    ("Circulacao / varizes", r"circulation|varicose|spider veins|circulaci[oó]n|v[aá]rices"),
    ("Neuropatia", r"neuropathy|numbness|tingling|neuropat[ií]a|hormigueo"),
    ("Fungo nas unhas", r"nail fungus|toenail fungus|yellow (?:toe)?nails|hongos"),
    ("Fascite plantar / dor nos pes", r"plantar fasciitis|heel pain|foot pain|fascitis|dolor de pies|sore feet"),
    ("Joanete", r"bunion|juanete"),
    ("Calcanhar rachado", r"cracked heels|dry heels|talones agrietados"),
    ("Ronco", r"snor(?:e|ing)|ronqu|roncar"),
    ("Bruxismo / mandibula", r"teeth grinding|bruxism|clench|tmj|jaw pain|bruxismo|mand[ií]bula"),
    ("Respiracao nasal", r"nasal breathing|mouth breathing|congestion|stuffy nose|respirar por la nariz"),
    ("Insonia / sono", r"insomnia|can'?t sleep|sleep better|deep sleep|insomnio|dormir"),
    ("Acne / cravos", r"acne|pimple|breakout|blackhead|zit|espinilla|granos|puntos negros"),
    ("Manchas", r"dark spots|hyperpigmentation|melasma|age spots|sun spots|manchas"),
    ("Rugas / flacidez", r"wrinkle|fine lines|sagging|crepey|loose skin|anti[- ]?aging|signs of aging|firming|arrugas|flacidez"),
    ("Poros", r"large pores|enlarged pores|poros"),
    ("Cicatrizes / estrias", r"scar|stretch marks|cicatri|estr[ií]as"),
    ("Papada", r"double chin|turkey neck|papada|jowls"),
    ("Olheiras / bolsas", r"dark circles|under[- ]eye bags|eye bags|puffy eyes|ojeras|bolsas"),
    ("Celulite", r"cellulite|celulitis"),
    ("Queda de cabelo", r"hair loss|thinning hair|bald|receding|ca[ií]da del cabello|alopecia"),
    ("Clareamento / sensibilidade dental", r"teeth whitening|yellow teeth|sensitive teeth|blanqueamiento|dientes"),
    ("Dor de cabeca / enxaqueca", r"migraine|headache|migra[ñn]a|dolor de cabeza"),
    ("Postura", r"posture|hunch|slouch|postura"),
]
_DOR_RX = [(n, re.compile(r, re.I)) for n, r in DORES]

ARGUMENTOS = [
    ("Prova clinica / medico", r"clinically|doctor[- ]recommended|dermatologist|physical therapist|podiatrist|chiropractor|m[eé]dico"),
    ("Sem remedio / sem agulha", r"drug[- ]free|no pills|no needles|non[- ]invasive|without surgery|sin cirug"),
    ("Em casa", r"at[- ]home|from home|en casa"),
    ("Resultado rapido", r"in (?:just )?\d+ (?:minutes|days|weeks)|instant(?:ly)?|overnight|en \d+ d[ií]as"),
    ("Garantia", r"money[- ]back|guarantee|risk[- ]free|garant[ií]a"),
    ("Desconto / oferta", r"\d+\s?% off|buy \d+ get|bogo|sale|discount|descuento|oferta|free gift|black friday"),
    ("Frete gratis", r"free shipping|env[ií]o gratis"),
    ("Viral / prova social", r"viral|tiktok|sold out|best[- ]?seller|reviews|\d+[,.]?\d*\+? (?:customers|sold)|million"),
    ("Antes e depois", r"before (?:and|&) after|antes y despu[eé]s"),
    ("Autoridade FDA", r"fda[- ](?:cleared|approved|registered)"),
    ("Coreano / K-beauty", r"korean|k-beauty|coreano"),
    ("Tecnologia nova", r"new technology|breakthrough|innovative|patented|nueva tecnolog"),
]
_ARG_RX = [(n, re.compile(r, re.I)) for n, r in ARGUMENTOS]

# --------------------------------------------------------------------------
# Marcas famosas / grandes redes: so servem como INSPIRACAO, nunca para revenda
# --------------------------------------------------------------------------
MARCAS_FAMOSAS = [
    "pantene", "nivea", "l'oreal", "loreal", "l'oréal", "olay", "neutrogena", "cerave", "la roche-posay",
    "la roche posay", "garnier", "maybelline", "dove", "aveeno", "clinique", "estee lauder", "estée lauder",
    "lancome", "lancôme", "dior", "chanel", "kiehl's", "shiseido", "clarins", "sk-ii", "philips", "oral-b",
    "crest", "colgate", "braun", "dyson", "theragun", "therabody", "hyperice", "homedics", "foreo", "nuface",
    "medicube", "cosrx", "dr. scholl", "dr scholl", "compeed", "vicks", "tylenol", "advil", "aleve", "voltaren",
    "icy hot", "salonpas", "bengay", "hims", "hers", "keeps", "nutrafol", "olaplex", "kerastase", "kérastase",
    "revlon", "conair", "remington", "panasonic", "omron", "sharper image", "currentbody", "solawave",
    "sephora", "ulta", "walgreens", "cvs", "target", "walmart", "amazon", "costco", "johnson & johnson",
    "procter", "unilever", "beiersdorf", "vaseline", "eucerin", "cetaphil", "bioderma", "vichy", "skinceuticals",
    "drunk elephant", "the ordinary", "paula's choice", "glossier", "fenty", "rare beauty", "charlotte tilbury",
    "beauty of joseon", "laneige", "innisfree", "sulwhasoo", "vt cosmetics", "anua", "torriden", "round lab",
    "hydro flask", "fitbit", "good feet", "goodfeet", "nordstrom", "macy's", "macys", "kohl's", "kohls",
    "bloomingdale's", "saks", "qvc", "hsn", "laura geller", "it cosmetics", "e.l.f.", "elf cosmetics", "nyx", "apple", "samsung", "garmin", "whoop", "oura", "renpho", "comfytemp", "vive health",
]
_MARCA_RX = re.compile(r"(?<![a-z])(" + "|".join(re.escape(m) for m in MARCAS_FAMOSAS) + r")(?![a-z])", re.I)


def marca_famosa(*textos):
    """Devolve a marca famosa encontrada no nome do anunciante/dominio/titulo, ou ''."""
    for t in textos:
        if not t:
            continue
        m = _MARCA_RX.search(sem_acento(str(t)).replace(".com", " "))
        if m:
            return m.group(1).lower()
    return ""


# --------------------------------------------------------------------------
# Filtro de segmento (exclusoes obrigatorias)
# --------------------------------------------------------------------------
# Itens FUNCIONAIS: nao sao "roupa convencional" (meias de compressao, cintas, joelheiras...)
_FUNCIONAL = re.compile(
    r"\b(compression|compresi[oó]n|brace|support|orthopedic|orthotic|posture|insoles?|inserts?|arch supports?|"
    r"heel cups?|toe separators?|bunion|knee|ankle|wrist|elbow|lumbar|splint|sleeve|diabetic socks|"
    r"recovery boots|compression boots|pneumatic|heated|heating|neuropathy|plantar|therapeutic|therapy|"
    r"rodillera|faja|medias de compresi[oó]n)\b", re.I)
_EXCLUSOES = [
    ("Suplemento / encapsulado / vitamina", re.compile(
        r"\b(supplements?|capsules?|caps\b|gummies|gummy|pills?|tablets?|vitamins?|multivitamins?|probiotics?|"
        r"prebiotics?|softgels?|tinctures?|protein powder|greens powder|collagen powder|drink mix|dietary|"
        r"nutrition(al)?|superfood|electrolytes?|creatine|ashwagandha|berberine|magnesium glycinate|"
        r"suplementos?|c[aá]psulas|vitaminas|gomitas|pastillas)\b|\b\d+\s?mg\b(?!\s*(?:/|per)\s*ml)", re.I)),
    ("Remedio de prescricao", re.compile(
        r"\b(prescription|rx\b|rx-only|prescribed|medications?|finasteride|dutasteride|tretinoin|"
        r"semaglutide|tirzepatide|ozempic|wegovy|mounjaro|zepbound|glp-?1|compounded|telehealth|"
        r"important safety information|ask your doctor about|side effects include|vibegron|elinzanetant|"
        r"tafamidis|secukinumab|receta m[eé]dica)\b", re.I)),
    ("Infoproduto / curso / digital / servico", re.compile(
        r"\b(online course|courses?|e-?books?|masterclass|webinars?|workshops?|coaching|coach|memberships?|"
        r"download (?:the|our) app|app store|google play|podcasts?|newsletters?|classes|lessons?|"
        r"appointments?|consultations?|book (?:a|your) (?:visit|consult)|clinics?|find a (?:\w+ )?doctor|"
        r"physical therapists? near|chiropract\w* near|insurance|medicare|medicaid|quiz to find|"
        r"digital (?:guide|program|download)|printable|curso|consulta gratis|cl[ií]nica|episodes?|mini ?series|"
        r"drama|chapters?|novel|watch (?:now|full)|streaming|full movie)\b", re.I)),
    ("Travesseiro", re.compile(r"\b(pillows?|almohadas?)\b(?!\s?case)", re.I)),
    ("Receita caseira", re.compile(r"\b(recipes?|home ?made remedy|home remedy|diy remedy|kitchen (?:trick|hack)|"
                                   r"receta casera|remedio casero)\b", re.I)),
    ("Falsificacao / replica", re.compile(r"\b(replicas?|counterfeit|knock-?offs?|1:1 copy|r[eé]plica)\b", re.I)),
    ("Roupa / calcado convencional", re.compile(
        r"\b(shoes?|sneakers?|sandals?|loafers?|footwear|clogs?|high heels|dress(es)?|jeans|leggings|pants|"
        r"shirts?|t-shirts?|hoodies?|sweatshirts?|jackets?|sweaters?|bras?|bralettes?|underwear|panties|"
        r"lingerie|shapewear|swimsuits?|bikinis?|apparel|clothing|outfits?|pajamas?|loungewear|boxers?|"
        r"briefs|robes?|ropa|zapatos|vestidos?|shapers?|bodysuits?|waist trainers?|corsets?|girdles?)\b", re.I)),
    ("Fora do segmento", re.compile(
        r"\b(dogs?|cats?|pets?|puppy|puppies|canine|feline|mattress(es)?|sofas?|couch(es)?|furniture|"
        r"recliners?|drills?|tool ?kits?|smartphones?|laptops?|toys?|snacks?|meals?|groceries|cookware|"
        r"jewelry|necklaces?|earrings|rings?|watches|cars?|tires|solar panels?|roofing|mortgage|loans?|"
        r"crypto|casino|betting|real estate|ski masks?|costumes?|halloween|perfumes?|fragrances?|cologne|"
        r"cookies?|pizza|candy|chocolates?|plants?|garden(?:ing)?|rust|leak|plumbing|pipes?|beanies?|hats?|"
        r"flags?|kitchen|knives|vacuum cleaners?|cleaning|detergent|laundry|lawn|fishing|hunting|guns?|"
        r"endoscopes?|cameras?|stickers?|decals?|silver|polish(?:ing)? cloth|tarnish|microphones?|mic|"
        r"phone cases?|chargers?|car seats?|tools?|screwdrivers?|keychains?|wallets?|backpacks?|"
        r"free scan|refit|in[- ]store|store near you|locations? near|art pens?|drawing|painting|crafts?|"
        r"coloring|scrapbook\w*|diamond painting)\b",
        re.I)),
]
_DOMINIO_EXCLUI = re.compile(
    r"(footwear|shoes|sneaker|apparel|clothing|fashion|boutique|fabfitfun|hingehealth|mattress|petco|chewy|"
    r"clinic|telehealth|pharmacy|rx\.|vitamin|supplement|nutra|probiotic|insurance|paw|pet|dog|cat-|"
    r"^lnk\.to$|linktr\.ee|bit\.ly|tinyurl|music|spotify)", re.I)
# Nome comercial de remedio: "GEMTESA® (vibegron)" / "Lynkuet® (elinzanetant) 60mg capsules"
_RX_MARCA = re.compile(r"®\s*\(([a-z]+)\)", re.I)


def keyword_proibida(termo):
    """Motivo se a palavra-chave so traria itens excluidos (capsulas, travesseiros, cursos...), senao ''."""
    s = sem_acento(termo or "")
    for motivo, rx in _EXCLUSOES:
        m = rx.search(s)
        if m and not (motivo == "Roupa / calcado convencional" and _FUNCIONAL.search(s) and not _ROUPA_SEMPRE.search(s)):
            return f"{motivo} ('{m.group(0)}')"
    if _NOMES_EXCLUIDOS.search(s) or marca_famosa(s):
        return "marca/produto excluido"
    return ""


def filtrar_segmento(titulo="", texto="", link="", anunciante=""):
    """(True, '') se e produto FISICO de saude/beleza que pode ser revendido; senao (False, motivo).
    Marca famosa NAO e excluida aqui: vira 'inspiracao' (veja marca_famosa) para nao esconder tendencias."""
    from urllib.parse import urlparse
    try:
        p = urlparse(link or "")
        dom = p.netloc.lower()
        caminho = p.path.replace("-", " ").replace("_", " ").replace("/", " ")
    except Exception:
        dom, caminho = "", ""
    tudo = sem_acento(" ".join(x for x in (titulo, texto, caminho, anunciante) if x))
    if _RX_MARCA.search(anunciante or "") or _RX_MARCA.search(titulo or ""):
        return False, "Remedio de prescricao (nome comercial de medicamento)"
    if dom and _DOMINIO_EXCLUI.search(dom):
        return False, f"Fora do segmento pelo site ({dom})"
    funcional = bool(_FUNCIONAL.search(tudo))
    for motivo, rx in _EXCLUSOES:
        m = rx.search(tudo)
        if not m:
            continue
        if motivo == "Roupa / calcado convencional" and funcional and not _ROUPA_SEMPRE.search(tudo):
            continue
        return False, f"{motivo} ('{m.group(0)}')"
    # regras da auditoria de 28/11 (versao do PC)
    if re.search(r"\b(cushions?)\b", tudo, re.I) and not funcional:
        return False, "Travesseiro ou almofada"
    if re.search(r"\b(collections?|quiz|blogs?|search|cart|clearance)\b", caminho, re.I):
        return False, "Pagina generica (colecao/quiz/blog) - sem produto verificavel"
    if _NOMES_EXCLUIDOS.search(tudo + " " + dom):
        return False, "Medicamento, suplemento, servico ou fora do nicho (lista da auditoria)"
    achados = {re.sub(r"(?<=[a-z])e?s$", "", m.group(0).lower()) for m in _CONTEXTO_SAUDE.finditer(tudo)}
    fortes, fracos = achados - _CONTEXTO_FRACO, achados & _CONTEXTO_FRACO
    if not fortes and len(fracos) < 2 and not dores(tudo):
        return False, "Sem contexto de saude ou beleza"
    if not (_POSITIVO.search(tudo) or _PROD_RX.search(tudo) or _TEC_TERMOS.search(tudo)):
        return False, "Sem evidencia positiva de produto fisico do nicho"
    return True, ""


_ROUPA_SEMPRE = re.compile(r"\b(bras?|bralettes?|shapewear|body ?shapers?|bodysuits?|waist trainers?|"
                           r"butt lift(?:er|ing)? (?:shorts|panties)|panties|lingerie|leggings)\b", re.I)
_CONTEXTO_SAUDE = re.compile(
    r"\b(pain|relief|ache|sore|injur\w*|recovery|therapy|therap\w*|massag\w*|posture|spine|neck|back|knee|shoulder|hip|"
    r"wrist|hand|finger|foot|feet|toe|toenail|nails?|heel|ankle|legs?|calf|arch|plantar|bunion|joint|muscle|nerve|"
    r"neuropathy|circulation|swelling|veins?|sleep|snor\w*|apnea|breath\w*|jaw|teeth|tooth|dental|gum|oral|"
    r"skin|face|facial|eyes?|under ?eye|lashes|brows?|lips?|chin|neck|wrinkl\w*|aging|acne|pimple|pores?|scars?|"
    r"stretch marks|cellulite|hair|scalp|bald\w*|beauty|cosmetic|serum|cream|lotion|cleanser|toner|ampoule|"
    r"moisturiz\w*|sunscreen|spf|collagen|peptide|retinol|glow|complexion|foundation|makeup|body|health\w*|"
    r"wellness|medical|orthopedic|brace|compression|heat(?:ing)?|cold|red light|infrared|led|ems|tens|"
    r"dolor|piel|cabello|rodilla|espalda|pies|belleza|salud)(?:e?s)?\b", re.I)
_CONTEXTO_FRACO = {"cream", "led", "body", "heat", "heating", "cold", "glow", "health", "wellness", "care", "hand",
                   "back", "nails", "nail", "face", "lips", "lip", "skin", "medical", "beauty"}
_NOMES_EXCLUIDOS = re.compile(r"\b(gemtesa|vibegron|lynkuet|elinzanetant|winona|happyv|happy v|clinic|ski mask|"
                              r"gummies|capsules|probiotic)\b", re.I)
_POSITIVO = re.compile(
    r"\b(massager|massage|microcurrent|ems|tens|led|red light|laser|heating pad|compression|electric|electronic|"
    r"device|therapy|scalp brush|serum|cream|lotion|gel|foundation|cleanser|mask|patch|brace|insoles?|"
    r"orthotics?|corrector|whitening|toothbrush|flosser|epilator|trimmer|roller|lash|eyelash|moisturizer|"
    r"sunscreen|balm|socks|sleeve|stretcher|splint|guard|strips|tape|applicator|wand)\b", re.I)


# --------------------------------------------------------------------------
# Utilitarios de texto
# --------------------------------------------------------------------------
def sem_acento(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode("ascii")


_STOP = set("""a an the and or of for to in on with by at from your you our my is are be this that it its as
new best top get buy now off free sale shop today only just more most up than how what why who will can
day days week weeks one two 2 3 x vs plus pro max mini ultra official store item us usa all
el la los las de del y o para con por en un una tu su mas nuevo""".split())
GENERICOS = re.compile(
    r"^(?:buy \d|get \d|\d+% off|sale|black friday|cyber monday|limited|free (?:gift|shipping)|"
    r"shop now|new arrival|clearance|last chance|ends? (?:soon|today)|special offer|\(sem link\))", re.I)


def tokens(s):
    return [t for t in re.findall(r"[a-z0-9]+", sem_acento(s or "").lower()) if t not in _STOP and len(t) > 1]


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def tecnologias(*textos):
    t = " ".join(x for x in textos if x)
    return [n for n, rx in _TEC_RX if rx.search(t)]


def dores(*textos):
    t = " ".join(x for x in textos if x)
    return [n for n, rx in _DOR_RX if rx.search(t)]


def argumentos(*textos):
    t = " ".join(x for x in textos if x)
    return [n for n, rx in _ARG_RX if rx.search(t)]


def subnicho(*textos):
    """Escolhe o subnicho com mais termos/dores presentes no texto (ou '' se nenhum)."""
    t = sem_acento(" ".join(x for x in textos if x)).lower()
    melhor, pts = "", 0
    for nome, termos in SUBNICHOS.items():
        p = 0
        for termo in termos["en"] + termos["es"]:
            tk = tokens(termo)
            if termo in t:
                p += 3
            elif tk and all(re.search(r"\b" + re.escape(x), t) for x in tk):
                p += 1
        if p > pts:
            melhor, pts = nome, p
    if not melhor:
        ds = dores(t)
        mapa = {"Dor cervical": "Ortopedia - cervical", "Dor lombar / ciatica": "Ortopedia - lombar",
                "Dor no joelho": "Ortopedia - joelho", "Dor no ombro": "Ortopedia - ombro",
                "Dor no quadril": "Ortopedia - quadril", "Maos / punhos / tunel do carpo": "Ortopedia - maos, punhos e dedos",
                "Articulacoes / artrite": "Articulacoes, rigidez e mobilidade",
                "Rigidez / recuperacao muscular": "Fisioterapia e reabilitacao",
                "Pernas cansadas / inchaco": "Circulacao e pernas", "Circulacao / varizes": "Circulacao e pernas",
                "Neuropatia": "Pes e podologia", "Fungo nas unhas": "Pes e podologia",
                "Fascite plantar / dor nos pes": "Pes e podologia", "Joanete": "Pes e podologia",
                "Calcanhar rachado": "Pes e podologia", "Ronco": "Sono e respiracao",
                "Bruxismo / mandibula": "Sono e respiracao", "Respiracao nasal": "Sono e respiracao",
                "Insonia / sono": "Sono e respiracao", "Acne / cravos": "Skincare e dermatologia",
                "Manchas": "Skincare e dermatologia", "Rugas / flacidez": "Skincare e dermatologia",
                "Poros": "Skincare e dermatologia", "Cicatrizes / estrias": "Skincare e dermatologia",
                "Papada": "Estetica facial e corporal", "Olheiras / bolsas": "Estetica facial e corporal",
                "Celulite": "Estetica facial e corporal", "Queda de cabelo": "Saude capilar",
                "Clareamento / sensibilidade dental": "Saude bucal", "Postura": "Ortopedia - cervical"}
        for d in ds:
            if d in mapa:
                return mapa[d]
        for rx, sub in _SUB_PRODUTO:
            if rx.search(t):
                return sub
    return melhor


_SUB_PRODUTO = [
    (re.compile(r"toothbrush|flosser|teeth|tooth|dental|oral|gum|mouthwash|tongue"), "Saude bucal"),
    (re.compile(r"scalp|hair|lash|brow"), "Saude capilar"),
    (re.compile(r"foot|feet|toe|insole|orthotic|heel|plantar|nail"), "Pes e podologia"),
    (re.compile(r"knee"), "Ortopedia - joelho"),
    (re.compile(r"neck|posture|cervical"), "Ortopedia - cervical"),
    (re.compile(r"back|lumbar|spine|sciatic"), "Ortopedia - lombar"),
    (re.compile(r"leg|calf|vein|compression"), "Circulacao e pernas"),
    (re.compile(r"snor|sleep|mouth tape|nasal|jaw|grind"), "Sono e respiracao"),
    (re.compile(r"massag|ems|tens|muscle|heating|heat pad|recovery|red light|infrared|stimulat"), "Fisioterapia e reabilitacao"),
    (re.compile(r"face|facial|eye|chin|jawline|cellulite|body sculpt|lifting|microcurrent|gua sha"), "Estetica facial e corporal"),
    (re.compile(r"skin|serum|cream|lotion|acne|pimple|pore|wrinkle|spot|collagen|peptide|toner|cleanser|mask|patch|sunscreen|foundation|makeup"), "Skincare e dermatologia"),
]


def idioma(texto):
    t = " " + sem_acento(texto or "").lower() + " "
    es = sum(t.count(f" {w} ") for w in ("el", "la", "los", "las", "de", "para", "con", "tu", "que", "y", "es", "por"))
    en = sum(t.count(f" {w} ") for w in ("the", "and", "your", "you", "for", "with", "to", "is", "of", "this", "it"))
    if es == en == 0:
        return "?"
    return "es" if es > en else "en"


def gancho(titulo, texto):
    """Primeira frase do criativo (o 'hook')."""
    base = (texto or titulo or "").strip()
    m = re.split(r"(?<=[.!?])\s+|\n", base, maxsplit=1)
    g = (m[0] if m else base).strip()
    return g[:160]


def nome_de_slug(link):
    """'/products/red-light-therapy-knee-pad' -> 'Red Light Therapy Knee Pad'."""
    from urllib.parse import urlparse
    try:
        partes = [p for p in urlparse(link).path.split("/") if p]
    except Exception:
        return ""
    for i, p in enumerate(partes):
        if p in ("products", "product", "p", "item", "pages", "lp", "offer", "offers") and i + 1 < len(partes):
            s = partes[i + 1]
            if re.search(r"[a-z]{3,}", s) and not re.fullmatch(r"[0-9a-f-]{16,}", s):
                return re.sub(r"[-_]+", " ", s).strip().title()[:90]
    return ""


def nome_util(titulo):
    t = (titulo or "").strip()
    return "" if not t or GENERICOS.search(t) or "{{" in t else t


# --------------------------------------------------------------------------
# Extracao de palavras-chave
# --------------------------------------------------------------------------
_TEC_TERMOS = re.compile(
    r"\b(red light|near infrared|infrared|led|ems|tens|microcurrent|radiofrequency|rf|ultrasonic|ionic|"
    r"pneumatic|air compression|compression|heated|heating|cold|cryo|vibration|percussion|pemf|magnetic|"
    r"cupping|microneedle|hydrocolloid|pdrn|salmon dna|copper peptide|peptide|exosome|collagen|retinal|"
    r"graphene|smart|electric|cordless|wireless|wearable|portable|orthopedic|hydrogel)\b", re.I)
_MARKETING = set("""best selling best-selling bestselling professional advanced perfect ultimate ultra premium luxury
original official authentic routine duo trio kit set bundle mini travel gift gifts free deluxe limited edition exclusive
holiday christmas value pack sample size new improved upgraded version series glow plump revive vitalizing reviving
targeted everyday daily signature classic iconic viral famous standard powerful surprise
transparent dynamic product type warehouse indicator delivers delivering offers offering features featuring
includes including provides providing lightweight mesh quad dual triple double single compact slim breathable
adjustable rechargeable upgraded powered""".split())
_ACESSORIO = re.compile(r"\b(strap|charging|charger|cord|cable|storage bag|case|pouch|replacement|refill|inserts?|"
                        r"gift card|e-?gift|sample|free gift|100% off|adapter|battery|stand|holder|warranty)\b", re.I)


def extrair_keywords(texto, max_kw=8):
    """Extrai frases de busca (2-4 palavras) com um SUBSTANTIVO de produto e um modificador
    (tecnologia, parte do corpo ou dor). Ex.: 'ems foot massager', 'red light therapy mask'."""
    if _ACESSORIO.search(texto or ""):
        return []
    out = []
    for frase_txt in re.split(r"[.!?;,:\n|()\[\]/]+|\s[-–]\s", sem_acento(texto or "").lower()):
        _extrair_frase(re.sub(r"[^a-z0-9 \-]", " ", frase_txt), out, max_kw)
        if len(out) >= max_kw:
            break
    return out


def _extrair_frase(t, out, max_kw):
    for m in _PROD_RX.finditer(t):
        antes = t[:m.start()].split()[-4:]
        frase = []
        for w in reversed(antes):
            if w in _STOP or w.isdigit() or len(w) < 2:
                break
            frase.insert(0, w)
            if len(frase) >= 4:
                break
        nucleo = m.group(1)
        if not frase:
            continue
        cand = " ".join(frase + [nucleo])
        mods = " ".join(frase)
        if not (_TEC_TERMOS.search(mods) or any(re.search(r"\b" + p + r"\b", mods) for p in PARTES_CORPO)
                or any(rx.search(mods) for _, rx in _DOR_RX)):
            continue
        # tira palavras soltas sem sentido no inicio (ex.: 'our', 'this') ja cobertas por _STOP
        cand = " ".join(w for w in cand.split() if w not in _MARKETING and not w.isdigit())
        cand = re.sub(r"\s+", " ", cand).strip()
        marca = marca_famosa(cand)
        while marca:   # a marca sai da frase; o produto/tecnologia fica
            cand = re.sub(r"\s+", " ", cand.replace(marca, " ")).strip()
            marca = marca_famosa(cand)
        if len(cand.split()) < 2:
            continue
        if 2 <= len(cand.split()) <= 5 and cand not in out and not any(cand in o for o in out):
            out.append(cand)
        if len(out) >= max_kw:
            break


# --------------------------------------------------------------------------
# Traducao EN -> ES (glossario local; sem API)
# --------------------------------------------------------------------------
FRASES_ES = {
    "neck massager": "masajeador de cuello", "back massager": "masajeador de espalda",
    "foot massager": "masajeador de pies", "leg massager": "masajeador de piernas",
    "knee massager": "masajeador de rodilla", "eye massager": "masajeador de ojos",
    "scalp massager": "masajeador de cuero cabelludo", "hand massager": "masajeador de manos",
    "massage gun": "pistola de masaje", "knee brace": "rodillera", "back brace": "faja para la espalda",
    "posture corrector": "corrector de postura", "wrist brace": "munequera", "compression socks": "medias de compresion",
    "compression boots": "botas de compresion", "heating pad": "almohadilla termica", "tens unit": "electroestimulador tens",
    "red light therapy": "terapia de luz roja", "led face mask": "mascarilla led", "led mask": "mascarilla led",
    "acne patches": "parches para el acne", "pimple patch": "parches para granos", "microneedle patch": "parches de microagujas",
    "teeth whitening": "blanqueamiento dental", "teeth whitening kit": "kit de blanqueamiento dental",
    "hair loss": "caida del cabello", "hair growth": "crecimiento del cabello", "nail fungus": "hongos en las unas",
    "plantar fasciitis": "fascitis plantar", "bunion corrector": "corrector de juanetes", "snoring": "ronquidos",
    "anti snoring device": "dispositivo antironquidos", "mouth tape": "cinta para la boca", "night guard": "protector bucal",
    "double chin": "papada", "dark circles": "ojeras", "under eye bags": "bolsas en los ojos", "cellulite": "celulitis",
    "wrinkles": "arrugas", "dark spots": "manchas oscuras", "stretch marks": "estrias", "sagging skin": "piel flacida",
    "microcurrent device": "aparato de microcorriente", "face lifting device": "aparato de lifting facial",
    "ems foot massager": "masajeador de pies ems", "neck stretcher": "estirador de cuello",
    "back stretcher": "estirador de espalda", "sciatica relief": "alivio de ciatica", "knee pain": "dolor de rodilla",
    "back pain": "dolor de espalda", "neck pain": "dolor de cuello", "joint pain": "dolor de articulaciones",
    "neuropathy": "neuropatia", "copper peptide": "peptido de cobre", "collagen mask": "mascarilla de colageno",
    "blackhead remover": "removedor de puntos negros", "water flosser": "irrigador dental", "gua sha": "gua sha",
    "scalp serum": "serum para cuero cabelludo", "eye mask": "antifaz", "cracked heels": "talones agrietados",
    "swollen legs": "piernas hinchadas", "tired legs": "piernas cansadas", "varicose veins": "varices",
}
_TOK_ES = {
    "massager": "masajeador", "brace": "soporte", "support": "soporte", "sleeve": "manga", "patch": "parche",
    "patches": "parches", "mask": "mascarilla", "device": "dispositivo", "pad": "almohadilla", "belt": "cinturon",
    "wrap": "envoltura", "boots": "botas", "socks": "calcetines", "insoles": "plantillas", "splint": "ferula",
    "corrector": "corrector", "stretcher": "estirador", "serum": "serum", "cream": "crema", "gel": "gel",
    "brush": "cepillo", "comb": "peine", "cap": "gorro", "helmet": "casco", "applicator": "aplicador",
    "roller": "rodillo", "lamp": "lampara", "light": "luz", "machine": "maquina", "trainer": "entrenador",
    "neck": "cuello", "back": "espalda", "knee": "rodilla", "shoulder": "hombro", "hip": "cadera", "hand": "manos",
    "wrist": "muneca", "foot": "pies", "feet": "pies", "toe": "dedos del pie", "leg": "piernas", "face": "facial",
    "eye": "ojos", "chin": "papada", "jaw": "mandibula", "scalp": "cuero cabelludo", "hair": "cabello",
    "teeth": "dientes", "nail": "unas", "heel": "talon", "ankle": "tobillo", "skin": "piel", "body": "corporal",
    "red": "roja", "heated": "termico", "heating": "termico", "electric": "electrico", "cordless": "inalambrico",
    "portable": "portatil", "compression": "compresion", "infrared": "infrarrojo", "magnetic": "magnetico",
    "smart": "inteligente", "silicone": "silicona", "acne": "acne", "pain": "dolor", "relief": "alivio",
}


def traduzir_es(frase):
    """Traduz uma frase de busca para o espanhol dos EUA. '' se nao souber traduzir com seguranca."""
    f = sem_acento(frase or "").lower().strip()
    if f in FRASES_ES:
        return FRASES_ES[f]
    for en, es in sorted(FRASES_ES.items(), key=lambda x: -len(x[0])):
        if f.endswith(" " + en):
            resto = f[:-len(en)].strip().split()
            if all(w in _TOK_ES or w.upper() in ("EMS", "TENS", "LED", "RF") for w in resto):
                return es + " " + " ".join(_TOK_ES.get(w, w) for w in resto)
    ws = f.split()
    if not ws or ws[-1] not in _TOK_ES or not all(w in _TOK_ES or w in ("ems", "tens", "led", "rf", "pdrn") for w in ws):
        return ""
    nucleo = _TOK_ES[ws[-1]]
    resto = ws[:-1]
    partes = [w for w in resto if w in PARTES_CORPO]
    mods = [_TOK_ES.get(w, w) for w in resto if w not in PARTES_CORPO]
    s = nucleo + (" de " + " y ".join(_TOK_ES[p] for p in partes) if partes else "") + (" " + " ".join(mods) if mods else "")
    return s.strip()


# --------------------------------------------------------------------------
# Notas regulatorias (nao presume eficacia; so avisa o que verificar)
# --------------------------------------------------------------------------
_REG = [
    (r"TENS|EMS|Microcorrente", "Estimulador eletrico: nos EUA costuma ser dispositivo medico FDA classe II "
                                 "(510(k)). Confirme o registro do fornecedor e evite alegar tratamento de doencas."),
    (r"Laser|Luz vermelha|Infravermelho", "Luz/laser de uso terapeutico ou capilar pode exigir 510(k) da FDA. "
                                          "Anuncie como bem-estar/estetica, sem prometer cura."),
    (r"Compressao pneumatica", "Compressao pneumatica para circulacao/linfedema e dispositivo medico regulado; "
                               "versoes 'massageador' sao bem-estar. Verifique a classificacao do produto."),
    (r"Radiofrequencia|Ultrassom", "Aparelho de RF/ultrassom estetico: verificar certificacoes (FCC/UL) e "
                                   "restricoes de alegacoes."),
    (r"Microagulhas", "Microagulhas: alegacoes de 'tratamento' atraem fiscalizacao; posicione como cosmetico."),
]


def nota_regulatoria(tecs, texto=""):
    j = " | ".join(tecs or [])
    notas = [n for rx, n in _REG if re.search(rx, j)]
    if re.search(r"fda[- ](cleared|approved)", texto or "", re.I):
        notas.append("O anuncio cita FDA: confirme o numero 510(k) do produto do fornecedor antes de repetir a alegacao.")
    return notas
