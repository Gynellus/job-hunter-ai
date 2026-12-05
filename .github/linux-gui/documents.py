"""Linux GUI check: render the example person's CV and cover letter (English and German),
convert them with LibreOffice and write page counts. No AI: the plans are written here."""

import sys
from datetime import date
from pathlib import Path

import yaml

from vjh.config import load_config
from vjh.documents.plan import CVPlan, EducationBlock, ExperienceBlock, Item, LetterPlan, Paragraph, SkillGroup
from vjh.documents.render import pdf_pages, render_cv, render_letter
from vjh.linux.pdf import to_pdf
from vjh.models import MasterProfile
from vjh.models.profile import HomeLocation

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
root = Path.cwd()
settings = load_config(root).settings
profile = MasterProfile.model_validate(yaml.safe_load((root / "examples/master_profile.example.yaml").read_text("utf-8")))
home = HomeLocation.model_validate(yaml.safe_load((root / "examples/home_location.example.yaml").read_text("utf-8")))

cv = CVPlan(
    summary=Item(text="Laboratory technician with hands-on PCR and genotyping experience in plant research.",
                 evidence_ids=["EV-LAB-001"]),
    focus_experience_ids=["exp_lab"],
    experience=[ExperienceBlock(experience_id="exp_lab", bullets=[
                    Item(text="Ran PCR and genotyping assays for breeding projects", evidence_ids=["EV-LAB-001"]),
                    Item(text="Kept laboratory records and sample logistics in order", evidence_ids=["EV-LAB-002"])]),
                ExperienceBlock(experience_id="exp_intern", bullets=[
                    Item(text="Supported field trials and phenotyping", evidence_ids=["EV-INT-001"])])],
    education=[EducationBlock(education_id="edu_msc", bullets=[])],
    skills=[SkillGroup(group="Laboratory", items=[Item(text="PCR", evidence_ids=["EV-LAB-001"]),
                                                  Item(text="Genotyping", evidence_ids=["EV-LAB-001"])])])

letter = LetterPlan(subject="Application: Laboratory Technician", salutation="Dear Hiring Team,",
                    sign_off="Kind regards", paragraphs=[
    Paragraph(kind="opening", text="I am applying for the Laboratory Technician position at your institute."),
    Paragraph(kind="evidence", text="In my current role I run PCR and genotyping assays every week and keep the "
              "laboratory records that the breeding teams rely on.", evidence_ids=["EV-LAB-001", "EV-LAB-002"]),
    Paragraph(kind="motivation", text="Your work on crop resilience is the kind of applied research I want to support."),
    Paragraph(kind="closing", text="I would be glad to tell you more in an interview.")])

lines = []
for lang in ("en", "de"):
    for kind, render in (("cv", lambda p, l=lang: render_cv(cv, profile, home, l, p, None,
                                                            settings.candidate.cv_conventions,
                                                            settings.candidate.home_city_names)),
                         ("letter", lambda p, l=lang: render_letter(letter, profile, home, l, p, "Saat GmbH",
                                                                    "Wien, Austria", date(2026, 12, 5),
                                                                    city_names=settings.candidate.home_city_names))):
        docx = out / f"Example_{kind}_{lang}.docx"
        render(docx)
        pdf, err = to_pdf(docx)
        lines.append(f"{docx.name}: " + (f"PDF ok, {pdf_pages(pdf)} page(s)" if pdf else f"NO PDF: {err}"))
(out / "documents.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
sys.exit(0 if all("PDF ok" in x for x in lines) else 1)
