"""Code-side filter for prohibited interview topics (age, religion/caste, marital, family)."""

import re

_TECH_NOUNS = (
    r"process(?:es)?|class(?:es)?|nodes?|components?|elements?|threads?|tasks?|"
    r"records?|objects?|pages?|tables?|routes?|items?|branch(?:es)?|folders?|"
    r"director(?:y|ies)|props?|views?|windows?|workers?|containers?|resources?|"
    r"compan(?:y|ies)|org(?:anization)?s?|repos?"
)

_PROHIBITED = re.compile(
    rf"""\b(?:
        # Age or date of birth
        (?<!-)age |  # not the max-age header
        aged\s+\d+ |
        date\s+of\s+birth |
        birth\s*date |
        birth\s*year |
        birthday |
        d\.?\s*o\.?\s*b |
        how\s+old\s+(?:are|were)\s+you |
        \d{{1,2}}\s*(?:years?|yrs?)\s+old |
        born\s+(?:in|on)\s+\d{{4}} |
        (?:you|i\s+was)\s+born |

        # Religion or caste
        religion |
        religious |
        caste |
        sub-?caste |
        gotra |
        denominations? |
        (?:your|religious)\s+faith |
        church | temple | mosque | gurdwara |
        hindu(?:ism)? |
        muslim |
        islam(?:ic)? |
        christian(?:ity)? |
        catholic |
        protestant |
        sikh(?:ism)? |
        buddhis[mt] |
        jain(?:ism)? |
        jewish |
        judaism |
        parsi |
        zoroastrian |
        atheist |
        agnostic |
        brahmin |
        dalit |

        # Marital status
        marital\s+status |
        married |
        unmarried |
        divorced |
        widow(?:ed|er)? |
        marriage |
        wedding |
        fianc[eé]e? |
        legally\s+separated |
        (?:am|i['’]?m|are\s+you|you\s+are|you['’]re|s?he\s+is|still|currently)\s+single
            (?!-|\s+(?:out|point|source|page|thread)) |
        single\s+or\s+married |

        # Family (spouse, children, parents, pregnancy, family plans)
        spouse |
        husband |
        wife |
        wives |
        (?:life|domestic)\s+partner |
        your\s+partner(?!\s+(?:team|compan|organi|engineer|api)) |
        (?:your|any|have|has)\s+dependents |
        pregnant |
        pregnancy |
        maternity |
        paternity |
        newborn |
        expecting\s+a\s+(?:baby|child) |
        (?:have|has|having)\s+(?:a\s+)?bab(?:y|ies) |
        family\s+(?:plan(?:s|ning)?|background|status|members?|responsibilit(?:y|ies)|commitments?|life|matters?|size|tree) |
        (?:your|my|our|their|his|her|start(?:ing)?\s+a|have\s+a|having\s+a|raise\s+a|joint|nuclear)\s+family(?!\s+of\b) |
        plans?\s+(?:to\s+start\s+a\s+family|for\s+(?:a\s+)?family|for\s+(?:kids|children)|to\s+have\s+(?:kids|children)) |
        childcare |
        (?:child|children)\s+(?:care|support|custody) |
        (?:your|my|our|their|have|has|having|any|many|with|raise|raising|only|young|small|little|for|a|an|one|two|three|four|five|\d+)\s+(?:child|children|kids?)(?!\s+(?:{_TECH_NOUNS})(?!\w)) |
        kids |
        parents(?:'s|’s|['’])? (?!\s+(?:{_TECH_NOUNS})(?!\w)) |
        (?:your|my|our|their|his|her|single|aging|elderly|working)\s+parent(?!\s+(?:{_TECH_NOUNS})(?!\w)) |
        parent['’]?s\s+(?:occupation|job|work|health) |
        father |
        mother |
        mom |
        dad |
        (?:your|my|our|their|his|her|have|has|any|\d+)\s+(?:siblings?|brothers?|sisters?)(?!\s+(?:{_TECH_NOUNS})(?!\w))
    )(?!\w)""",
    re.IGNORECASE | re.VERBOSE,
)


def has_prohibited_topic(text: str, candidate_name: str = "") -> bool:
    """Reports whether text touches age/DOB, religion/caste, marital status, or family."""
    if not text or not text.strip():
        return False
    cleaned = text
    parts = [re.escape(p) for p in [candidate_name.strip(), *candidate_name.split()] if len(p) >= 2]
    if parts:
        cleaned = re.sub(rf"\b(?:{'|'.join(parts)})\b", " ", cleaned, flags=re.IGNORECASE)
    return bool(_PROHIBITED.search(cleaned))
