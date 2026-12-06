import json
import re
from pathlib import Path


with Path(__file__).with_suffix(".json").open(encoding="utf-8") as knowledge_file:
    ENTRIES = json.load(knowledge_file)


TOPICS = {
    "company": (
        r"(?:tell me )?about (?:la fortuna(?: bakeshop)?|your bakery)",
        r"what is la fortuna(?: bakeshop)?",
        r"when (?:did la fortuna(?: bakeshop)? (?:start|open)|was la fortuna(?: bakeshop)? founded)",
        r"history of la fortuna(?: bakeshop)?",
        r"(?:unsa ang|ano ang) la fortuna(?: bakeshop)?",
        r"(?:kanus-a nagsugod|kailan itinatag ang) la fortuna(?: bakeshop)?",
    ),
    "specialties": (
        r"(?:what (?:are|is) (?:your|the bakery's) )?(?:specialties|signature (?:products|breads))",
        r"what is la fortuna(?: bakeshop)? (?:known|famous) for",
        r"(?:unsa(?:y| ang)?|ano(?: ang|ng)) (?:inyong |ninyo(?:ng)? )?(?:specialty|specialties|espesyalidad)(?: ninyo)?",
    ),
    "locations": (
        r"where (?:are you(?: located)?|is (?:la fortuna(?: bakeshop)?|your bakery|(?:the |your )?flagship(?: bakery| branch)?))",
        r"(?:(?:la fortuna|bakery|flagship) )?(?:address|location)",
        r"(?:asa(?: man)?|saan|nasaan) (?:ang )?(?:la fortuna(?: bakeshop)?|(?:inyong|inyong flagship) (?:bakery|branch)|(?:the )?bakery|mo)",
        r"saan kayo(?: matatagpuan)?",
    ),
    "other_branches": (
        r"(?:what are|where are) (?:your|the|la fortuna's) (?:other )?branches",
        r"(?:do you have|are there) (?:any )?other branches",
        r"(?:branches|branch locations|other branches)",
        r"(?:naa ba moy|may (?:iba pa ba kayong|kayong)) (?:laing |ibang )?branches",
    ),
    "hours": (
        r"(?:what are (?:your|the) )?(?:opening hours|business hours|operating hours|store hours|hours)",
        r"(?:what time|when) (?:do you|does la fortuna(?: bakeshop)?) (?:open|close)(?: today)?",
        r"(?:are you|is la fortuna(?: bakeshop)?) open(?: now| today| tomorrow| on (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?)?",
        r"(?:unsa(?:y|ng| ang) orasa?|anong oras) (?:mo )?(?:moabli|mosira|magbukas|bukas|magsasara)(?: kayo)?",
        r"(?:abli ba mo|bukas ba kayo)(?: karon| ngayon| today)?",
    ),
    "contact": (
        r"(?:how (?:can|do) i contact (?:you|la fortuna(?: bakeshop)?|the bakery))",
        r"(?:what is (?:your|the) )?(?:contact (?:number|information|details)|phone number|email address)",
        r"(?:unsa(?:y| ang)?|ano(?: ang|ng)) (?:inyong )?(?:contact number|email address)(?: ninyo)?",
        r"(?:unsaon pag contact ninyo|paano kayo makokontak)",
    ),
    "prices": (
        r"(?:prices|price list|presyo)",
        r"(?:how much (?:is|are)|what is the price of|tagpila(?: ang)?|magkano(?: ang| yung)?) .+",
    ),
    "ordering": (
        r"(?:how (?:can|do) i order|can i order online|do you (?:deliver|take preorders)|delivery|preorders?)",
        r"(?:unsaon pag order(?: online)?|paano (?:umorder|mag-order)(?: online)?|naa moy delivery|may delivery ba kayo)",
    ),
    "comparison": (
        r"(?:how (?:do|can) i )?compare (?:bread|breads|products)",
        r"(?:unsaon pag|paano mag) compare (?:og |ng )?(?:bread|tinapay|products)",
    ),
    "feedback": (
        r"(?:how (?:do|can) i (?:leave|send|submit) feedback|feedback|paano magbigay ng feedback)",
    ),
}

MISSING_DETAILS = {
    "other_branches": "a list of other branches",
    "hours": "opening or closing hours",
    "contact": "contact details",
    "prices": "prices",
    "ordering": "ordering or delivery details",
}


def bakery_reply(message):
    question = message.casefold().replace("’", "'").strip(" ?!.")
    question = re.sub(r"\s+(?:po|palihog|please)$", "", question)
    for topic, patterns in TOPICS.items():
        if any(re.fullmatch(pattern, question) for pattern in patterns):
            entry = ENTRIES[topic]
            if entry["answer"] and entry["source"]:
                return entry["answer"]
            detail = MISSING_DETAILS.get(topic, "information on that topic")
            return f"I don’t have verified {detail} for La Fortuna Bakeshop."
    return None
