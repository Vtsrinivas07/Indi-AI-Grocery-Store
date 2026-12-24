#!/usr/bin/env python3
"""
Fine-tune google/flan-t5-base on Indian-language grocery parsing.
Trains a seq2seq model that converts free-text grocery requests → structured JSON.
Saves the result to models/indi-grocery-parser.

Usage:
    pip install transformers datasets accelerate
    python scripts/finetune.py

The agent/nodes.py parse_order_node can optionally load this model as a
fallback when FINETUNED_MODEL_DIR is set in the environment.
"""
import os
from datasets import Dataset
from transformers import (
    AutoTokenizer,
    AutoModelForSeq2SeqLM,
    Seq2SeqTrainer,
    Seq2SeqTrainingArguments,
    DataCollatorForSeq2Seq,
)

BASE_MODEL  = "google/flan-t5-base"
OUTPUT_DIR  = os.environ.get("FINETUNED_MODEL_DIR", "models/indi-grocery-parser")
INPUT_MAX   = 128
OUTPUT_MAX  = 256
PREFIX      = "parse grocery list: "

# ── Training corpus ───────────────────────────────────────────
# Extend with real WhatsApp transcripts for production quality.
TRAIN = [
    # English
    ("2 kg tomatoes and 1 kg onions",
     '[{"name":"tomatoes","quantity":2,"unit":"kg"},{"name":"onions","quantity":1,"unit":"kg"}]'),
    ("half dozen eggs and 500g butter",
     '[{"name":"eggs","quantity":6,"unit":"piece"},{"name":"butter","quantity":500,"unit":"g"}]'),
    ("one litre oil and 200g paneer",
     '[{"name":"cooking oil","quantity":1,"unit":"litre"},{"name":"paneer","quantity":200,"unit":"g"}]'),
    ("5 bananas 2 apples 1 kg grapes",
     '[{"name":"bananas","quantity":5,"unit":"piece"},{"name":"apples","quantity":2,"unit":"piece"},{"name":"grapes","quantity":1,"unit":"kg"}]'),
    ("sugar 1kg salt 500g mustard oil 1 litre",
     '[{"name":"sugar","quantity":1,"unit":"kg"},{"name":"salt","quantity":500,"unit":"g"},{"name":"mustard oil","quantity":1,"unit":"litre"}]'),
    # Hindi
    ("ek kilo chawal, aadha kilo dal",
     '[{"name":"rice","quantity":1,"unit":"kg"},{"name":"lentils","quantity":0.5,"unit":"kg"}]'),
    ("do litre doodh, ek packet atta",
     '[{"name":"milk","quantity":2,"unit":"litre"},{"name":"atta","quantity":1,"unit":"pack"}]'),
    ("3 kg aloo, 2 kg tamatar, 1 kg pyaz",
     '[{"name":"potatoes","quantity":3,"unit":"kg"},{"name":"tomatoes","quantity":2,"unit":"kg"},{"name":"onions","quantity":1,"unit":"kg"}]'),
    ("ek dozen anda, aadha kilo makhan",
     '[{"name":"eggs","quantity":12,"unit":"piece"},{"name":"butter","quantity":500,"unit":"g"}]'),
    ("do packet namak, ek kilo cheeni, 500g besan",
     '[{"name":"salt","quantity":2,"unit":"pack"},{"name":"sugar","quantity":1,"unit":"kg"},{"name":"gram flour","quantity":500,"unit":"g"}]'),
    # Telugu
    ("rendu kilo tomato, oka litre palu",
     '[{"name":"tomatoes","quantity":2,"unit":"kg"},{"name":"milk","quantity":1,"unit":"litre"}]'),
    ("oka kilo vendakaya, rendu kilo beerakaya",
     '[{"name":"okra","quantity":1,"unit":"kg"},{"name":"ridge gourd","quantity":2,"unit":"kg"}]'),
    ("muu kilo biyyam, oka kilo pappu",
     '[{"name":"rice","quantity":3,"unit":"kg"},{"name":"lentils","quantity":1,"unit":"kg"}]'),
    ("rendu dozen gudlu, oka packet soada",
     '[{"name":"eggs","quantity":24,"unit":"piece"},{"name":"soda","quantity":1,"unit":"pack"}]'),
]


def build_dataset(data: list) -> Dataset:
    return Dataset.from_dict({
        "input":  [PREFIX + d[0] for d in data],
        "output": [d[1]          for d in data],
    })


def tokenize_fn(batch, tokenizer):
    model_in = tokenizer(
        batch["input"], max_length=INPUT_MAX, truncation=True, padding="max_length"
    )
    with tokenizer.as_target_tokenizer():
        labels = tokenizer(
            batch["output"], max_length=OUTPUT_MAX, truncation=True, padding="max_length"
        )
    model_in["labels"] = labels["input_ids"]
    return model_in


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    model     = AutoModelForSeq2SeqLM.from_pretrained(BASE_MODEL)

    dataset   = build_dataset(TRAIN)
    tokenized = dataset.map(
        lambda b: tokenize_fn(b, tokenizer),
        batched=True,
        remove_columns=["input", "output"],
    )

    args = Seq2SeqTrainingArguments(
        output_dir=OUTPUT_DIR,
        num_train_epochs=12,
        per_device_train_batch_size=4,
        learning_rate=3e-4,
        warmup_steps=20,
        predict_with_generate=True,
        logging_steps=10,
        save_strategy="epoch",
        fp16=False,
        report_to="none",
    )

    trainer = Seq2SeqTrainer(
        model=model,
        args=args,
        train_dataset=tokenized,
        tokenizer=tokenizer,
        data_collator=DataCollatorForSeq2Seq(tokenizer, model=model, padding=True),
    )

    print(f"Fine-tuning {BASE_MODEL} on {len(TRAIN)} examples…")
    trainer.train()
    trainer.save_model(OUTPUT_DIR)
    tokenizer.save_pretrained(OUTPUT_DIR)
    print(f"\n✅ Model saved to {OUTPUT_DIR}")

    # Quick sanity test
    from transformers import pipeline
    pipe = pipeline("text2text-generation", model=OUTPUT_DIR, tokenizer=OUTPUT_DIR)
    for test in [
        "2 kg tamatar aur ek litre doodh",
        "rendu kilo vendakaya, oka packet uppu",
        "3 apples, 500g paneer",
    ]:
        out = pipe(PREFIX + test, max_new_tokens=256)[0]["generated_text"]
        print(f"  Input:  {test}")
        print(f"  Output: {out}\n")


if __name__ == "__main__":
    main()
