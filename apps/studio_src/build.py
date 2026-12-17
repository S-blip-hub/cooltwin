import json
from pathlib import Path
h = Path(__file__).parent
plan_file = next((p for p in [h / "../../outputs/rp_hall_plan.json", h / "rp_hall_plan.json"] if p.exists()), None)
note = ""
if plan_file:
    r = json.loads(plan_file.read_text())
    lk = lambda x: f"₹{x / 1e5:.0f} lakh"
    note = (f"The whole RP Hall plan ({r['rooms']} rooms in older G+2 and newer G+3 blocks) comes to about {lk(r['total'])} "
            f"for all three tiers where needed, against about {lk(r['ac_capital'])} for ACs in its {r['ac_rooms']} hottest rooms "
            f"plus {lk(r['ac_energy_yr'])} of electricity every year.")
html = (h / "template.html").read_text()
engine = (h / "engine.js").read_text().replace("if (typeof module !== 'undefined') module.exports = CT;", "")
html = html.replace("/*__RPNOTE__*/", note).replace("/*__DATA__*/", "const DATA = " + (h / "data.json").read_text() + ";").replace("/*__ENGINE__*/", engine)
(h / "cooltwin_studio.html").write_text(html)
print("written", len(html), "|", note)
