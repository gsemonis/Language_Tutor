# Language-teaching research: notes for course design

Gathered 2026-11-30 to check the course design against second-language
acquisition (SLA) research. Effect sizes are as reported by the sources; most
come from abstracts or summaries, not full papers. Items marked *(from memory)*
are well-known findings that this search didn't re-verify.

## 1. Spaced practice and retrieval (strong evidence)
- **Spacing beats cramming for L2 learning.** Kim & Webb (2022, *Language Learning*), 48 studies: medium to large effects. Longer gaps retain better on delayed tests. Expanding and equal intervals work about equally well.
- **Retrieval beats re-study.** Trying to recall an answer before seeing it is better than reviewing it. Delayed feedback increased the benefit of spacing.
- **For the course:** every review should ask the learner to *recall* first and only then show or say the answer. Daily spaced review matters more than the weekly review day.

## 2. Vocabulary: frequency and coverage (strong evidence)
- Comfortable listening needs about **95–98% of the words to be known**. For colloquial speech, about **3,000 word families give roughly 95% coverage**, and 5,000–6,000 give 98% (van Zeeland & Schmitt; Nation 2006).
- **For the course:** 90 days gives about 600–800 items, far short of 3,000, so *which* words are taught matters a lot. Prioritise high-frequency words, including function words (que, de, pero, porque, también, entonces), over low-frequency topic words.

## 3. Explicit teaching and corrective feedback (moderate to strong evidence)
- Brief explicit explanation of a pattern generally beats pure exposure *(from memory: Norris & Ortega 2000; Spada & Tomita 2010)*.
- **Prompts beat recasts.** A prompt pushes the learner to fix the error themselves ("almost, check the ending"); a recast just says the correct form. Lyster & Saito (2010), though from only 7 studies.
- Explicit feedback gives larger short-term gains; implicit feedback may hold up longer (Li 2010). The effect depends on the grammar point.
- **For the course:** when the learner makes an error, prompt first, then give the correct model, and keep grammar notes short.

## 4. Pronunciation and perception (strong evidence)
- **Hearing many different voices improves perception (HVPT).** Uchihara, Karas & Thomson (2025), 79 studies: g ≈ 0.67–0.92, gains retained, some generalisation. Effects were larger with **more than 10 talkers** and real-word stimuli. Perception gains partly carry over to production.
- Pronunciation instruction works, especially with feedback and longer training *(from memory: Lee, Jang & Plonsky 2015)*.
- **For the course:** use many voices, not one teacher voice. Score pronunciation against reference text (Azure). Introduce Venezuelan sounds gradually.

## 5. Listening (moderate evidence, some debate)
- The main beginner problem is **decoding connected speech**: L2 listeners recognised about 60% of words in connected speech, against about 95% for native speakers (Field; cited secondhand).
- Bottom-up work (dictation, finding word boundaries, hearing phrases at natural speed) suits lower levels. But Yeldham (2018) found bottom-up gains didn't automatically improve overall comprehension, so mix it with meaning-focused listening.
- **For the course:** add a few minutes of natural-speed connected-speech work every day from the start, rather than leaving fast speech until unit 14.

## 6. Comprehension vs. production, and tasks (mixed evidence)
- Comprehension practice mostly builds understanding, and production practice mostly builds speaking *(from memory: Shintani, Li & Ellis 2013)*. The goal here is both, so keep both, with **listening before speaking** for each new item.
- Task-based teaching (communicating to reach a goal) shows moderate effects (g ≈ 0.6 after re-analysis of Bryfonski & McKay's d = 0.93), but researchers say the evidence is not yet solid enough to show it beats other approaches (Boers & Faez 2026).
- **For the course:** turn later dialogues into goal-driven tasks ("find out where she's from and order for both of you"), not just recited scripts.

## 7. AI conversation partners (early but positive)
- Meta-analysis of speech-enabled LLM chatbots: **g = 0.68** on L2 outcomes (19 studies, N = 2,643). Several studies also report lower speaking anxiety. Most primary studies are small and short.
- **For the course:** supports using an LLM for free conversation and feedback. Relevant to the open LLM decision.

## 8. Grading, reading and session length (added 2026-12-16)

- **Grading reviews:** FSRS works about as well for people who mostly grade Again or Good. "Hard" is the most misused grade when it rests on judgement. Response time is a long-standing measure of L2 automaticity and is linked to fluency, but evidence that scheduling by speed beats plain spaced repetition is thin. **Successive relearning** (Rawson, Dunlosky): relearn a missed item to one correct recall within the session, then space it out. Higher criteria help, with quickly diminishing returns.
  → Engine: objective Hard (hint or retry), speed only for Easy and relative to the learner's own times, missed items repeated within the session.
- **Reading vs listening:** written and spoken L2 word forms are partly separate. Transfer depends on proficiency, cognates and L1 phonology. Reading while listening may help link them (evidence still limited).
  → Engine: a `read` facet, text shown during audio, and a texting exercise.
- **Session length:** no proven ideal number of minutes. Spaced, daily practice beats massed practice. The "10–15 minute attention span" is a myth with weak sources, though attention lapses do increase over a session and vary a lot between people. Duolingo targets at least 15 min a day. One small study found moderate users gained more than very heavy users.
  → Course: 30 minutes, logged, reviewed after 1–2 weeks of real use.

## 9. Course review (added 2026-12-20)

- **Alphabet first?** Spanish spelling is regular, so letter *sounds* are worth teaching early (small studies, suggestive). No good evidence found on letter *names* for adult beginners.
- **Related words together:** mixed. More mix-ups between related words, but no clear difference in final scores (Nakata & Suzuki 2019).
- **Heard vs. read vocabulary:** learners know fewer words by ear than in writing, and aural knowledge predicts listening better, especially for weaker listeners. Disputed: one dissertation (Iizuka 2024) found the two highly related. Correlational.
  → Test listening with no text on screen.
- **Level in 90 days:** Instituto Cervantes Los Angeles lists three 30-hour courses for A1 and four for A2, so about 90 hours for A1. This course is 45 hours.
- **Vocabulary pace:** one summary of Webb & Nation puts a dedicated student at about 400 word families a year (secondhand, not checked). This course plans about 700 items in 90 days; phrases share words, so the two aren't directly comparable.
- **Review load, our own simulation** (FSRS defaults, 90% retention, 5 new-item days in 6, learner forgets as FSRS predicts; same-day repeats not counted). Average due cards a day in days 60-90:

  | New items per lesson | 1 facet | 2 facets | 4 facets |
  |---|---|---|---|
  | 12 | 45 | 87 | 177 |
  | 10 | 37 | 72 | 146 |
  | 8 | 30 | 59 | 116 |

  At about 10 s a card (an assumption), the 6-minute review slot holds about 36.

## Sources
- Nakata & Suzuki (2019), related and unrelated words: https://www.cambridge.org/core/product/F58BA8D70385603B9C42E408BFCB8A10
- Word learning in English and Spanish spelling systems: https://pubmed.ncbi.nlm.nih.gov/27609455/
- Letter-sound teaching with English pupils learning Spanish: https://ora.ox.ac.uk/objects/uuid:4d61924b-5951-4010-b1db-8ba5f3224fa7/files/r47429c45t
- Vocabulary and listening among L1-Spanish learners (longitudinal): https://portalcientifico.unav.edu/documentos/66fae61b39f11b4c6fbea9df?lang=fr
- Iizuka (2024), Does modality matter?: https://drum.lib.umd.edu/items/13e1da9b-6f9a-43fd-966a-9710bd7a6809
- Instituto Cervantes Los Angeles, course structure: https://cervantes.org/us/los-angeles/en/learning-teaching/frequently-asked-questions-about-our-spanish-courses
- Kim & Webb (2022), spaced practice meta-analysis: https://www.researchgate.net/publication/358406370_The_Effects_of_Spaced_Practice_on_Second_Language_Learning_A_Meta-Analysis
- Spacing out retrieval practice, meta-analysis: https://www.researchgate.net/publication/339735899_A_meta-analytic_review_of_the_benefit_of_spacing_out_retrieval_practice_episodes_on_retention
- Repetition, retrieval and spaced practice (Wiley encyclopedia): https://onlinelibrary.wiley.com/doi/abs/10.1002/9781405198431.wbeal20349
- Spaced practice, flashcards vs. fill-in-the-blanks: https://www.researchgate.net/publication/376584142
- Vocabulary needed to use English (replication of van Zeeland & Schmitt, Nation): https://www.cambridge.org/core/journals/language-teaching/article/how-much-vocabulary-is-needed-to-use-english-replication-of-van-zeeland-schmitt-2012-nation-2006-and-cobb-2007/1D217A56A2E0056E67802A6A8360FDDE
- Nation (2006), How large a vocabulary: https://www.wgtn.ac.nz/__data/assets/pdf_file/0018/1626120/2006-How-large-a-vocab.pdf
- Corrective feedback timing (Li 2026 replication): https://onlinelibrary.wiley.com/doi/10.1111/lang.70019
- Corrective feedback meta-analysis by feature: https://link.springer.com/article/10.1186/s40862-020-00097-9
- Feedback and target features (Chinese EFL): https://www.degruyterbrill.com/document/doi/10.1515/CJAL-2022-0208/html
- Effectiveness of corrective feedback (Li 2010): https://www.researchgate.net/publication/229940242
- HVPT meta-analysis (Uchihara et al. 2025): https://www.cambridge.org/core/journals/studies-in-second-language-acquisition/article/high-variability-phonetic-training-hvpt-a-metaanalysis-of-l2-perceptual-training-studies/6ABB8C1F32D88D53EA8D05A4565E76F6
- HVPT perception → production meta-analysis: https://www.cambridge.org/core/journals/applied-psycholinguistics/article/does-perceptual-high-variability-phonetic-training-improve-l2-speech-production-a-metaanalysis-of-perceptionproduction-connection/E38D8F5CE65DC708137B0E95F97C6BC7
- Field on L2 listening (summary): https://gianfrancoconti.com/2025/03/19/transforming-l2-listening-instruction-powerful-insights-from-prof-john-field-the-leading-expert-in-the-field/
- Yeldham (2018), bottom-up vs. top-down: https://www.researchgate.net/publication/328427866
- TBLT re-analysis (Xuan et al. 2025): https://journals.sagepub.com/doi/10.1177/13621688221131127
- Boers & Faez (2026), TBLT meta-analysis critique: https://journals.sagepub.com/doi/10.1177/13621688231167573
- Speech-enabled LLM chatbots meta-analysis (2026): https://doi.org/10.1515/iral-2026-0172
- AI conversation bots and L2 speaking (2025): https://www.nature.com/articles/s41599-025-05550-z
- Anki FSRS FAQ: https://docs.ankiweb.net/faqs/frequently-asked-questions-about-fsrs.md
- Pass/fail vs four-button grading (forum analysis): https://forums.ankiweb.net/t/pass-fail-grading-as-default/34147/120
- Reaction time and spaced retrieval in EFL (Frontiers 2026): https://www.frontiersin.org/journals/education/articles/10.3389/feduc.2026.1849750/full
- Successive relearning (Rawson & Dunlosky 2022): https://journals.sagepub.com/doi/full/10.1177/09637214221100484
- Criterion level in retrieval practice: https://link.springer.com/article/10.3758/s13423-013-0434-z
- Modality effects in vocabulary acquisition: https://escholarship.org/uc/item/0r76k9xk
- L2 word recognition, does modality matter: https://cambridge.org/core/journals/bilingualism-language-and-cognition/article/l2-word-recognition-in-frenchenglish-late-bilinguals-does-modality-matter/9480DB81E92B00CD63D3375B00438907
- Bimodal input and L1 effects (Chen 2024): https://ira.lib.polyu.edu.hk/bitstream/10397/108076/1/Chen_First_Language_Effects.pdf
- Distributed instruction (Rohrer 2015): http://uweb.cas.usf.edu/~drohrer/pdfs/Rohrer2015EDPR.pdf
- Distributed practice and L2 vocabulary: https://journals.openedition.org/lexis/5652
- Attention span during lectures (Bradbury 2016): https://pubmed.ncbi.nlm.nih.gov/28145268/
- Attention during lectures (Wilson & Korn 2007): https://www.tandfonline.com/doi/abs/10.1080/00986280701291291
- Duolingo, time spent learning: https://blog.duolingo.com/time-spent-learning-well
- Engagement intensity and gains (Frontiers 2026): https://www.frontiersin.org/journals/education/articles/10.3389/feduc.2025.1715111/pdf
