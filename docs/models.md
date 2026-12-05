# Models for the station's agents

First written by Claude on 2026-12-05 from public guides and leaderboards.
Bosun keeps it up to date: `docs/` is deck, so propose changes and Javi
merges. Speeds below are the guides' estimates, not measurements on Javi's
PC. Measure before relying on them, and write the real numbers in here.

## The machines

- **Javi's PC does the heavy lifting.** RTX 3060 with 12 GB of video memory,
  16 GB of RAM, Ryzen 5 5600X. It already runs LM Studio (Qwen 3.5 9B),
  ComfyUI (WAI-Illustrious-SDXL, an anime image model), SillyTavern and
  Talemate. Its services are reachable over Tailscale only.
- **The laptop (the station)** has 8 GB of RAM and Intel graphics: no local
  models. It uses the PC's.
- **Bosun can't reach the PC yet.** Its walls block the tailnet on purpose.
  Opening one narrow door (only the PC's model server) is a keel decision
  for Javi.
- **Bosun runs on Javi's Claude plan**, so everything it does counts against
  his usage. Bulk work (drafts, captions, images, video, voice) belongs on
  the PC's local models, which cost nothing per use.

## Language models (12 GB card, 4-bit GGUF)

- **Agents and tool calling: Qwen3.7-Plus** (MoE, about 25-30B total, 7-8B
  active). q4_K_M is about 8 GB plus context; about 40 tokens/s on a 3060 in
  community runs. Best tool-calling and coding scores of the 12 GB options.
- **Writing, summaries, chat: Gemma 4 12B.** q4_K_M about 7-8 GB, about 40
  tokens/s. Also reads images.
- **Already installed: Qwen 3.5 9B** (about 7 GB). Keep it as the default
  until the others are tested.
- **Fast and light: LFM2.5 8B-A1B** (about 5.5 GB, very fast) for lots of
  small, simple jobs.
- **Hermes 4** starts at 14B: fits at 4-bit with little room left for
  context.
- **Uncensored:** "abliterated" builds (refusals removed) of the models
  above, for example huihui_ai's on Hugging Face and Ollama. Check them on
  the UGI leaderboard (Hugging Face space `DontPlanToEnd/UGI-Leaderboard`):
  W/10 is how willing a model is to answer, NatInt is whether it's still
  smart. Abliteration often costs some intelligence, so test before
  switching.
- Long agent runs (past about 20 turns) overflow 12 GB at full context:
  summarize and start fresh.

## Images

- SDXL-class models are the comfortable fit for 12 GB. WAI-Illustrious-SDXL
  is already installed for anime.

## Video (ComfyUI)

- **Wan 2.2 TI2V-5B, Q8 GGUF (5.4 GB): the best fit.** About 5-second clips
  at 720p. Expect minutes per clip; no measured 3060 timing published yet.
- **Wan 2.2 A14B, Q4 GGUF:** better quality, slower; relies on RAM
  offloading, and 16 GB of RAM is below the 32 GB guides recommend.
- **LTX-2.5** is the only one with built-in audio, but too big for 12 GB in
  practice.
- Vertical 9:16 isn't covered by the guides; it needs custom sizes. Test it.

## Voice (text to speech)

- **Chatterbox-Turbo** (350M, MIT license, clones a voice from 5-10 seconds
  of audio): best quality; commercial use allowed.
- **Kokoro** (82M): fast, preset voices. Check its license before selling.
- **Piper:** runs on CPU, light, MIT.
- Not for anything sold: IndexTTS-2 (non-commercial license).

## Where to look

- **Hugging Face:** model cards (read the license), GGUF builds (bartowski,
  unsloth), the UGI leaderboard for uncensored models, LMArena and
  Artificial Analysis for general strength.
- **Kaggle:** a models hub (mostly mirrors like Gemma), datasets, and free
  notebook GPUs (about 30 hours a week per 2026 guides) for jobs too big for
  the PC. Needs Javi's account: agents don't sign up for things.
- **Ollama library and LM Studio's catalog:** the easiest installs on the
  PC.

## Rules that matter for making money

- **Licenses:** check commercial use before selling anything a model made.
- **TikTok** (Creator Rewards: 18+, 10k followers, 100k views in 30 days,
  videos over a minute): fully AI-generated videos don't qualify, and
  unlabeled AI content is penalized.
- **YouTube** (since July 2026): original, AI-assisted videos can earn;
  generic, repetitive, template-made ones can't, and a channel with too many
  loses monetization.
- So: label AI content, and put real creative input in it.
- **Agents make; Javi publishes, signs up and spends.** Bosun's walls don't
  move for this.

## Open decisions for Javi

1. Give Bosun one narrow door to the PC's model server (keel change), or
2. run a separate agent on the PC driven by a local model, so bulk work
   costs no Claude usage at all.

## Sources

- SpecPicks, Qwen3.7-Plus vs Gemma 4 12B for local agents on 12 GB (updated 2026-10-13)
- ModelFit, best models for the RTX 3060 (updated 2026-11-30)
- ToolCenter, UGI leaderboard review (2026-09-20)
- InsiderLLM, local AI video generation (updated 2026-12-02)
- FindSkill, best open-source TTS 2026 (updated 2026-05-15)
- Storrito, TikTok's AI monetization restrictions; TechCrunch, YouTube's AI content rules (2026-07-20)
- AICreditMart, Kaggle free GPU guide 2026
