"""Ask CoolTwin in the browser: streamlit run demo/streamlit_app.py

Without a language model it shows the best passages. To add one, set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY as
environment variables or as Streamlit secrets.
"""
import os, sys
from pathlib import Path
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        if name in st.secrets:
            os.environ.setdefault(name, str(st.secrets[name]))
except FileNotFoundError:
    pass  # no secrets file: search still works

from assistant import tools
from assistant.ask import REFUSAL, ask
from assistant.llm import ChatModel, LLMError
from assistant.retrieve import Retriever

EXAMPLES = ["Will water drip from the clay panel onto my bed?", "Which single measure gives the best cooling for the money?",
            "Why not just put an air conditioner in each room?", "How hot did a top storey room get at its worst in 2024?"]

st.set_page_config(page_title="Ask CoolTwin", page_icon="🌡️", layout="centered")
st.title("Ask CoolTwin")
st.write("Questions about cooling hostel rooms without air-conditioning, answered from the project's own documents with sources.")


@st.cache_resource(show_spinner="Reading the documents")
def retriever() -> Retriever:
    return Retriever()


model = ChatModel.from_env()
if model:
    model.timeout = 60
question_tab, simulator_tab = st.tabs(["Ask a question", "Rank the fixes"])

with question_tab:
    picked = st.pills("Examples", EXAMPLES, label_visibility="collapsed")
    typed = st.text_input("Your question", max_chars=300, placeholder="Or type your own question")
    question = typed.strip() or picked
    if question:
        with st.spinner("Looking it up"):
            try:
                answer = ask(question, model, retriever(), k=8 if model else 3)
            except LLMError:
                st.info("The language model is not answering right now, so here are the best passages.")
                answer, model = ask(question, None, retriever(), k=3), None
        st.subheader(question)
        if answer.text == REFUSAL:
            st.warning(REFUSAL)
        elif model:
            st.write(answer.text)
            for w in answer.warnings:
                st.warning(f"Check this answer: {w}")
            for c in answer.tool_calls:
                with st.expander(f"Simulator run: {c['tool']}"):
                    st.json(c["result"])
        for i, p in enumerate(answer.passages, 1):
            with st.expander(f"[{i}] {p.cite}", expanded=model is None and i == 1):
                st.write(p.text)

with simulator_tab:
    st.write("The physics model tests every fix on a top-floor hostel room through the real April and May 2024 heatwave.")
    budget = st.slider("Budget per room (INR)", 500, 20000, 5000, 500)
    result = tools.rank_fixes(budget_inr=budget)
    room = result["room_today"]
    st.write(f"Without any fix this room peaks at {room['peak_C']} °C, against a comfort limit of {room['comfort_limit_C']} °C.")
    if result["fixes"]:
        table = pd.DataFrame(result["fixes"]).drop(columns="name")
        table.columns = ["Fix", "Cost (INR)", "Overheating removed (%)", "Peak lower by (°C)", "Nights lower by (°C)"]
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption("Best value first: overheating removed per rupee.")
    else:
        st.info("No fix fits this budget. The cheapest costs INR 1,200.")

st.caption("Search joins keyword matching (BM25) and word embeddings. Room figures come from a simulation, not yet from "
           "measured rooms. [Code and test results](https://github.com/S-blip-hub/cooltwin/tree/main/assistant)")
