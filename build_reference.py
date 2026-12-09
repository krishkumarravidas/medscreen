import re
import pandas as pd

SRC = r"PASTE\YOUR\PATH\TO\medicines.csv"     # the Kaggle medicines.csv path you used before
OUT = "data/medicines_kaggle.csv"

df = pd.read_csv(SRC, dtype=str,
                 usecols=["medicine_name", "manufacturer", "composition",
                          "dosage_form", "price_inr", "is_discontinued"])
print("start:", len(df))

df = df[df["dosage_form"].str.lower() == "allopathy"]
df = df[df["is_discontinued"].str.lower() == "false"]
df = df[df["manufacturer"].notna() & (df["manufacturer"].str.len() >= 4)]
df = df[df["manufacturer"].str.lower() != "fever"]
df = df[df["price_inr"].notna()]
print("after filters:", len(df))

FORMS = (r"\b(tablet|tablets|capsule|capsules|syrup|suspension|injection|infusion|drops|"
         r"gel|cream|ointment|lotion|solution|powder|sachet|spray|respules|inhaler|kit|oral)\b.*$")
df["name"] = df["medicine_name"].str.replace(FORMS, "", regex=True, flags=re.I).str.strip()
df["composition"] = df["composition"].fillna("").str.replace(r'[\[\]"]', "", regex=True)
df = df[df["name"].str.len() >= 4]
df["key"] = df["name"].str.lower()
df = df.drop_duplicates(subset=["key"])

out = df[["name", "composition", "manufacturer"]].copy()
out["source"] = "Kaggle dataset (unverified origin)"
out.to_csv(OUT, index=False)
print("saved", len(out), "rows to", OUT)