"""Nationality as people write it ("Zambian", "Zambia") and as WIPO Connect keeps it (a country number, "0894").
Only an exact, unmistakable match counts: "Congolese" alone could be either Congo, so it is left for a person."""
import re

# number: country, what its people are called, other ways of writing it
COUNTRIES = {
    "0894": ("Zambia", "Zambian", "zambain", "zambiam", "zamibian", "republic of zambia"),
    "0716": ("Zimbabwe", "Zimbabwean"), "0454": ("Malawi", "Malawian"), "0508": ("Mozambique", "Mozambican"), "0834": ("Tanzania", "Tanzanian"),
    "0180": ("DR Congo", "Congolese (DR Congo)", "democratic republic of congo", "democratic republic of the congo", "drc", "congolese drc"),
    "0178": ("Congo-Brazzaville", "Congolese (Brazzaville)", "republic of congo", "republic of the congo"),
    "0024": ("Angola", "Angolan"), "0516": ("Namibia", "Namibian"), "0072": ("Botswana", "Motswana", "batswana"), "0710": ("South Africa", "South African"),
    "0426": ("Lesotho", "Mosotho", "basotho"), "0748": ("Eswatini", "Swazi", "swaziland"), "0404": ("Kenya", "Kenyan"), "0800": ("Uganda", "Ugandan"),
    "0646": ("Rwanda", "Rwandan", "rwandese"), "0108": ("Burundi", "Burundian"), "0231": ("Ethiopia", "Ethiopian"), "0232": ("Eritrea", "Eritrean"),
    "0706": ("Somalia", "Somali"), "0566": ("Nigeria", "Nigerian"), "0288": ("Ghana", "Ghanaian"), "0120": ("Cameroon", "Cameroonian"),
    "0686": ("Senegal", "Senegalese"), "0466": ("Mali", "Malian"), "0384": ("Ivory Coast", "Ivorian", "cote d ivoire"), "0694": ("Sierra Leone", "Sierra Leonean"),
    "0430": ("Liberia", "Liberian"), "0270": ("Gambia", "Gambian", "the gambia"), "0818": ("Egypt", "Egyptian"), "0504": ("Morocco", "Moroccan"),
    "0012": ("Algeria", "Algerian"), "0788": ("Tunisia", "Tunisian"), "0729": ("Sudan", "Sudanese"), "0728": ("South Sudan", "South Sudanese"),
    "0450": ("Madagascar", "Malagasy"), "0480": ("Mauritius", "Mauritian"),
    "0826": ("United Kingdom", "British", "uk", "great britain", "england", "english", "scottish", "welsh"), "0372": ("Ireland", "Irish"),
    "0840": ("United States", "American", "usa", "us", "united states of america"), "0124": ("Canada", "Canadian"), "0036": ("Australia", "Australian"),
    "0554": ("New Zealand", "New Zealander"), "0356": ("India", "Indian"), "0586": ("Pakistan", "Pakistani"), "0050": ("Bangladesh", "Bangladeshi"),
    "0144": ("Sri Lanka", "Sri Lankan"), "0156": ("China", "Chinese"), "0392": ("Japan", "Japanese"), "0276": ("Germany", "German"),
    "0250": ("France", "French"), "0380": ("Italy", "Italian"), "0724": ("Spain", "Spanish"), "0620": ("Portugal", "Portuguese"),
    "0528": ("Netherlands", "Dutch", "the netherlands"), "0056": ("Belgium", "Belgian"), "0752": ("Sweden", "Swedish"), "0578": ("Norway", "Norwegian"),
    "0208": ("Denmark", "Danish"), "0246": ("Finland", "Finnish"), "0756": ("Switzerland", "Swiss"), "0040": ("Austria", "Austrian"),
    "0616": ("Poland", "Polish"), "0643": ("Russia", "Russian"), "0300": ("Greece", "Greek"), "0422": ("Lebanon", "Lebanese"),
    "0376": ("Israel", "Israeli"), "0388": ("Jamaica", "Jamaican"), "0076": ("Brazil", "Brazilian"), "0192": ("Cuba", "Cuban"),
}


def _plain(text) -> str:
    return " ".join(re.sub(r"[^a-z]+", " ", str(text or "").lower()).split())


_BY_TEXT = {_plain(n): code for code, names in COUNTRIES.items() for n in names}


def code_of(text) -> str:
    """The country number for a nationality someone wrote, or nothing when it is not certain."""
    return _BY_TEXT.get(_plain(text), "")


def people(code) -> str:
    """ "0894" -> "Zambian". Nothing for a country not listed here."""
    return COUNTRIES[code][1] if code in COUNTRIES else ""
