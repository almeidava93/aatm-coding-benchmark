# External-cause coding differs between the ACI-BENCH splits: examples

Material for the paper (README §3, #17). The gold codes are Yuan et al.'s ICD-10-CM annotations (CC BY-NC 4.0). The note excerpts are from ACI-BENCH (Yim et al., CC BY 4.0), quoted from the HISTORY OF PRESENT ILLNESS section. They are short, and quoted verbatim.

## Summary

ICD-10-CM chapter 20 (V00–Y99) codes how an injury happened (the mechanism), where (Y92, place of occurrence) and during what activity (Y93).

| Split | Notes with an injury code (S/T) | Of those, with an external-cause code | External-cause codes |
|---|---|---|---|
| train | 13 | **13** | 24 |
| valid | 6 | **0** | 0 |
| test | 17 | **0** | 0 |

Every injury note in train has its external cause coded, and no injury note in validation or test does: 0 of 23, including notes whose mechanism is stated as clearly as in train. Both conventions are valid, since the official guidelines make external-cause reporting voluntary unless a payer or state requires it (Section I.C.20). The splits follow different ones, and neither Yuan et al. nor Symphony says so.

## Matched examples

### 1. Slipping on ice while taking out the trash: the same injury, coded differently

| | Train, D2N065 | Test, D2N162 |
|---|---|---|
| Note | "she slipped on a patch of ice while taking out the trash" | "he slipped and fell on the ice while taking out the trash" |
| Injury code | S93.401A, sprain of unspecified ligament of right ankle, initial encounter | S93.401A, the same code |
| Mechanism | **W00.0XXA**, fall on same level due to ice and snow | — |
| Place | **Y92.009**, unspecified place in a private residence | — |
| Activity | **Y93.E9**, other interior property and clothing maintenance | — |

The two notes describe the same event in nearly the same words and get the same injury code. The train note gets three external-cause codes and the test note none. This is the clearest example for the paper.

### 2. Skiing knee injuries

| | Train, D2N067 | Test, D2N204 |
|---|---|---|
| Note | "she was downhill skiing", "she ran into a tree and twisted her right knee" | "he was skiing with some friends" |
| Injury code | S83.521A, sprain of posterior cruciate ligament of right knee | S80.01XA, contusion of right knee |
| External causes | **W22.8XXA**, striking against or struck by other objects; **Y93.23**, activity: snow (alpine) (downhill) skiing | — |

### 3. Motor vehicle accidents

| | Train, D2N005 | Test, D2N115 | Test, D2N127 |
|---|---|---|---|
| Note | "after she was rear-ended in a motor vehicle accident" | "after he was involved in a motor vehicle accident" | "involved in a motor vehicle accident in 02/2022" |
| Injury code | S62.662A, nondisplaced fracture of distal phalanx of right middle finger | S16.1XXA, strain of muscle, fascia and tendon at neck level | S13.9XXD, sprain of joints and ligaments of neck, subsequent encounter |
| External cause | **V89.2XXA**, person injured in unspecified motor-vehicle accident, traffic | — | — |

### 4. Falls during sport

| | Note | Injury code | External causes |
|---|---|---|---|
| Train, D2N018 | "she was playing volleyball yesterday and fell and landed on her arm" | S42.201A, fracture of upper end of right humerus | **W01.0XXA**, fall from slipping or tripping; **Y93.68**, activity: volleyball |
| Train, D2N048 | "she was playing tennis … and fell on the dorsal aspect of her right foot" | S93.324A, dislocation of tarsometatarsal joint of right foot | **W19.XXXA**, unspecified fall; **Y30.XXXA**, falling from a high place, undetermined intent |
| Test, D2N147 | "he was tackled a couple of times playing pick up football and landed on his right shoulder" | S43.81XA, sprain of right shoulder girdle | — |
| Test, D2N195 | "he went up for a rebound while playing basketball and felt a pop in his knee" | S83.411A, sprain of medial collateral ligament of right knee | — |
| Test, D2N188 | "she fell while in mountain biking lessons" | S93.401A, sprain of right ankle | — |

D2N048 also shows the train convention isn't always applied well. Y30.XXXA (a fall from a high place, intent undetermined) doesn't match a fall while playing tennis.

### 5. Validation

| | Note | Injury code | External causes |
|---|---|---|---|
| Valid, D2N077 | "she slipped on the stairs while carrying a laundry basket" | S52.531D, Colles' fracture of right radius, subsequent encounter | — |

Under the train convention, this note would get a fall on stairs (W10) and an activity code.

## Effect on the systems

The systems were tuned on a 20-note sample of train, where coding external causes is rewarded. On test, where the gold has none, every external-cause code is a false positive.

| | S0 | S1 | S2 |
|---|---|---|---|
| External-cause codes output per test run (5-run mean) | 1.8 | 26.4 | 41.0 |
| Test micro-F1, frozen results | 72.5 | 68.5 | 69.1 |
| Test micro-F1 without chapter-20 codes (post hoc) | 72.7 | 72.2 | 74.6 |

The last row is a post-hoc sensitivity analysis: the same rule for every system, applied after the final runs (#17). It is not a result of the frozen configurations.

## Suggested wording for the paper

> The ICD-10-CM annotations of ACI-BENCH code external causes (chapter 20) inconsistently across splits: all 13 injury notes in the training split carry external-cause codes (24 codes), while none of the 23 injury notes in the validation and test splits do, including notes describing the same mechanism in nearly identical words (e.g. a fall on ice while taking out the trash: three external-cause codes in D2N065, none in D2N162). Both practices are permitted by the official guidelines, which make external-cause reporting voluntary. On the test split, systems that report external causes are therefore penalised in precision.
