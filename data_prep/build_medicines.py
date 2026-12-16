"""Build data/medicines.csv (the reference list identify_drug matches against)
from the Kaggle "Indian Medicine Master Dataset" medicines.csv.

Usage:
    python -m data_prep.build_medicines "C:/path/to/out_india/medicines.csv"
"""
import re
import sys
import pandas as pd

SRC = sys.argv[1] if len(sys.argv) > 1 else r"PASTE\YOUR\PATH\TO\out_india\medicines.csv"
OUT = "data/medicines.csv"

# Rows we checked by hand against a real strip photo. They always stay, at the top.
VERIFIED = pd.DataFrame([{
    "name": "Dolo-650", "composition": "Paracetamol IP 650 mg",
    "manufacturer": "Micro Labs Limited",
    "source": "strip photo; matches Kaggle row 1398421",
}])

df = pd.read_csv(SRC, dtype=str, usecols=[
    "medicine_name", "manufacturer", "dosage_form", "composition",
    "is_discontinued", "source_count"])
df["source_count"] = pd.to_numeric(df["source_count"], errors="coerce").fillna(0).astype(int)
print("start:", len(df))

# 1) Strips only hold tablets and capsules: keep only those.
FORM = r"\b(?:tablets?|capsules?|caplets?)\b"
df = df[df["medicine_name"].str.contains(FORM, case=False, na=False)]
print("tablets/capsules:", len(df))

# 2) Drop discontinued medicines and rows with no composition.
df = df[(df["is_discontinued"] != "True") & df["composition"].notna()]
print("not discontinued, has composition:", len(df))

# 3) Must appear in at least 2 of the dataset's source datasets (removes most junk rows).
df = df[df["source_count"] >= 2]
print("seen in 2+ sources:", len(df))

# 4) One source put an illness category ("Fever", "Allergies"...) in the manufacturer
#    column; those rows have no dosage_form. Treat their manufacturer as unknown.
df.loc[df["dosage_form"].isna(), "manufacturer"] = None

# 5) Clean the name: cut the form word and anything after it (pack size etc.).
#    "Dolo 650mg Tablet 15 S" -> "Dolo 650mg"
df["name"] = (df["medicine_name"]
              .str.replace(r"\s*" + FORM + r".*$", "", regex=True, flags=re.I)
              .str.replace(r"\s+", " ", regex=True).str.strip())
df = df[df["name"].str.len() >= 3]

# 6) Clean the composition: remove ["..."] wrappers and extra spaces.
df["composition"] = (df["composition"].str.replace(r'[\[\]"]', "", regex=True)
                     .str.replace(r"\s+", " ", regex=True).str.strip())

# 7) Remove duplicates. "Dolo 650 Mg", "Dolo 650mg" and "DOLO-650MG" are the same medicine.
def key(name):
    k = re.sub(r"[^a-z0-9]+", " ", name.lower())
    k = re.sub(r"(\d)\s+(mg|mcg|g|ml|iu)\b", r"\1\2", k)   # "650 mg" -> "650mg"
    return " ".join(k.split())

df["key"] = df["name"].map(key)
df["has_mfr"] = df["manufacturer"].notna()
# keep the best row per medicine: has a manufacturer, then seen in the most sources
df = df.sort_values(["has_mfr", "source_count"], ascending=False)
df = df.drop_duplicates(subset=["key"])
print("unique medicines:", len(df))

out = df[["name", "composition", "manufacturer"]].copy()
out["manufacturer"] = out["manufacturer"].fillna("")
out["source"] = "Kaggle Indian Medicine Master Dataset (source_count " + df["source_count"].astype(str) + ")"

# 8) Verified rows first; drop any Kaggle row that is the same medicine.
verified_keys = set(VERIFIED["name"].map(key)) | {key(n) + "mg" for n in VERIFIED["name"]}
out = out[~df["key"].isin(verified_keys)]
out = pd.concat([VERIFIED, out.sort_values("name")], ignore_index=True)

out.to_csv(OUT, index=False)
print("saved", len(out), "rows to", OUT)
