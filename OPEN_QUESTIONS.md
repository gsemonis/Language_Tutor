# Open Questions

Only questions that are still open. When one is settled, record the outcome where it
belongs (code, docs/architecture.md, docs/engine_design.md or the course) and delete
it here; git history keeps the discussion.

## 1. Which Whisper model?
- **A.** `large-v3`: detects the language well, but tidies wrong or accented speech into correct Spanish.
- **B.** `whisper-large-v3-turbo-latam`: about 3× faster and closer to what was literally said, but poor at telling languages apart.
- So far both transcribe the learner and a native Venezuelan speaker correctly, except slang ("¡Épale, chamo!" → "Epa, lechamo" / "le echamos").
- **Decide by:** a few more native clips. Possible split: B for learner answers, A for language detection.

## 2. Give Whisper the expected words as a hint?
- Passing the expected answer (`initial_prompt` / hotwords) should help with short words and slang, but could make a wrong answer look right.
- **Test:** hint on, say a wrong answer, and check it isn't "corrected".

## 3. Curriculum
- **Learner to review** `courses/es-VE/course.yaml`, especially the unit order and pace.
- Dialogues use `{name}` for the learner's name. Where does it come from: a setting, or asked on first run?
- 12 of the 147 most common Spanish words aren't planned yet: han, estado, mundo, les, mas, sea, hecho, sólo, contra, gobierno, forma, sido.

## 4. App
- **Hosting:** self-host on this machine (keeps the GPU for Whisper, $0; `tailscale serve` for phone and tablet) or Azure (no GPU, so speech-to-text would move to Azure). Leaning towards self-hosting.
- **LLM:** leaning towards Claude Haiku 5.5 (estimated at 1–3¢ per session).

## 5. Scheduled reviews (after 1–2 weeks of lessons)
- **Session length:** check logged accuracy and latency within sessions; lengthen past 30 minutes if performance holds up.
- **Speed-based Easy:** turn on once there's enough latency data, and check the native-reference pronunciation thresholds against real logs.
