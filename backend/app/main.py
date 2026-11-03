from fastapi import FastAPI, UploadFile, File, HTTPException
from pathlib import Path
import pandas as pd
import uuid

app = FastAPI(title="Autonomous ML Engineer")

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/")
def home():
    return {"message": "Autonomous ML Engineer API is running!"}


@app.post("/datasets/upload")
async def upload_dataset(file: UploadFile = File(...)):

    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are supported"
        )

    dataset_id = str(uuid.uuid4())
    file_path = UPLOAD_DIR / f"{dataset_id}.csv"

    try:
        contents = await file.read()
        file_path.write_bytes(contents)

        df = pd.read_csv(file_path)

        return {
            "dataset_id": dataset_id,
            "filename": file.filename,
            "rows": len(df),
            "columns": list(df.columns),
            "preview": df.head().fillna("").to_dict(orient="records")
        }

    except Exception as e:
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(e))