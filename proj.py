import os
import pytesseract
from transformers import pipeline
import pdfplumber
import spacy
import chromadb
import numpy as np
from sentence_transformers import SentenceTransformer, util
from PIL import Image

# Load models
nlp = spacy.load("en_core_web_sm")
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
qa_model = pipeline("text-generation", model="gpt2")

db = chromadb.PersistentClient(path="./resume_db")
collection = db.get_or_create_collection(name="resumes")

def extract_text_from_image(image_path):
    """Extract text from an image using OCR."""
    image = Image.open(image_path)
    text = pytesseract.image_to_string(image)
    return text

def extract_text_from_pdf(pdf_path):
    """Extract text from a PDF using pdfplumber."""
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text += page.extract_text() + "\n"
    return text

def process_resume(text):
    """Extract structured data from the resume text."""
    doc = nlp(text)
    resume_data = {ent.label_: ent.text for ent in doc.ents}
    return resume_data

currresid = None
def embed_and_store(resume_id, text):
    """Convert text into embeddings and store in ChromaDB."""
    global currresid
    embedding = embedding_model.encode(text, convert_to_numpy=True).tolist()
    collection.add(
        ids=[resume_id],
        embeddings=[embedding],
        metadatas=[{"text": text}]
    )

    currresid = resume_id

def find_similar_resumes(query_text, top_k=1):
    """Find resumes similar to the query text."""
    query_embedding = embedding_model.encode(query_text, convert_to_numpy=True).tolist()
    results = collection.query(query_embeddings=[query_embedding], n_results=top_k)
    

    return results["documents"][0] if results else []

import re

def format_resume(resume_text):
    """Extracts structured information from a resume and formats it neatly."""
    
    doc = nlp(resume_text)

    name = None
    email = None
    phone = None

    for ent in doc.ents:
        if ent.label_ == "PERSON" and not name:
            name = ent.text
        elif ent.label_ == "EMAIL" and not email:
            email = ent.text

    phone_match = re.search(r"\+?\d[\d -]{8,}\d", resume_text)
    if phone_match:
        phone = phone_match.group()

    sections = {
        "Education": r"Education\n(.*?)(?=\n\n|Projects|Technical Skills|Positions|$)",
        "Projects": r"Personal Projects\n(.*?)(?=\n\n|Technical Skills|Positions|$)",
        "Technical Skills": r"Technical Skills and Interests\n(.*?)(?=\n\n|Positions|Achievements|$)",
        "Positions of Responsibility": r"Positions of Responsibility\n(.*?)(?=\n\n|Achievements|$)",
        "Achievements": r"Achievements\n(.*?)(?=\n\n|$)",
    }

    formatted_resume = f"""
    ### Candidate Resume ###
    **Name:** {name if name else "N/A"}
    **Email:** {email if email else "N/A"}
    **Phone:** {phone if phone else "N/A"}
    
    """

    for section, pattern in sections.items():
        match = re.search(pattern, resume_text, re.DOTALL | re.IGNORECASE)
        if match:
            formatted_resume += f"**{section}**:\n{match.group(1).strip()}\n\n"

    return formatted_resume.strip()


def qa_answer(query):
    results = collection.get(ids=[currresid])

    if results and "metadatas" in results and len(results["metadatas"]) > 0:
        resume_text = results["metadatas"][0]["text"]
        formatted_resume = format_resume(resume_text)

    inputtext = f"""
    Resume:\n{formatted_resume}\n
    Instructions: You are an expert career coach. Answer based on the resume.
    Question: {query}
    Answer:
    """
    response = qa_model(inputtext, max_new_tokens=100, min_length=100, num_return_sequences=1, temperature=0.5, top_k=25, top_p=0.9, truncation=True, early_stopping=False)

    print(response[0]["generated_text"])



pdf_text = extract_text_from_pdf("NIT_Allahabad_Resume.pdf")
# image_text = extract_text_from_image("sample_resume.jpg")


all_text = pdf_text


structured_data = process_resume(all_text)
embed_and_store("resume_1", all_text)

print("no. of resumes in db", collection.count())



# similar_resumes = find_similar_resumes(query)


job_description = "Looking for a Machine Learning Engineer with Python expertise and cloud knowledge."

resume_embedding = embedding_model.encode(all_text, convert_to_tensor=True)
job_embedding = embedding_model.encode(job_description, convert_to_tensor=True)

similarity_score = util.pytorch_cos_sim(resume_embedding, job_embedding)

print("Resume-Job Matching Score:", similarity_score.item())

print("Similar Resumes Found:")
# for resume in similar_resumes:
#     print(resume)

while True:
    query = input("enter your input: ")
    if query == "quit":
        break
    qa_answer(query)