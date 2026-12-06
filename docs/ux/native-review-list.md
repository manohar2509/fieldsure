# Native review list

**Update 5 Dec 2026:** the technician screens now also exist in Devanagari and Telugu script, in `apps/web/src/core/copyNative.ts`. Those strings are drafts and need a native reader too, in the same way as the Roman words below. Read the script versions on a phone, with the real device fonts.

Every technician-facing string that is not plain English, for a Hindi speaker and a Telugu speaker to check. The words are romanised (Latin script) on purpose, the way technicians type and read on a phone. Mark each row ok or write the better wording. Placeholders like {a} are filled in by the app. The strings live in `apps/web/src/core/copy.ts`, and a test checks that all three languages have the same keys.

Things to check beyond wording:
- The spoken confirm phrase: English YES CONFIRM, Hinglish HAAN CONFIRM, Telugu AVUNU CONFIRM. It must match what the voice agent accepts (see `docs/ux/technician-ux-review.md`).
- Tone: short, polite, no jargon, the same word for the same thing everywhere.
- Numbers and units are formatted by the app (rupees with Indian grouping, kg and pieces), not here.

## Hinglish (hi-en)

139 strings differ from English.

| Key | English | Hinglish (hi-en) |
|---|---|---|
| `greeting` | Hello {a} | Namaste {a} |
| `homeTitle` | Today's jobs | Aaj ka kaam |
| `otherJobs` | Other jobs ({a}) | Doosre kaam ({a}) |
| `pastJobs` | Past jobs ({a}) | Purane kaam ({a}) |
| `noJobs` | No job now. Ask the office. | Abhi koi kaam nahi. Office se pooch lo. |
| `backToJobs` | Back to jobs | Kaam par wapas |
| `start` | START | SHURU |
| `stop` | STOP | ROKO |
| `holdToTalk` | HOLD AND SPEAK | DABAKE BOLO |
| `talking` | TAP TO SEND | BHEJO |
| `talkingHint` | Talking. Tap again to send. | Bol rahe ho. Bhejne ke liye phir dabao. |
| `noisyHint` | Hold the button and speak, or tap once to talk and tap again to send. | Button dabake bolo, ya ek baar dabao, bolo, phir dabake bhejo. |
| `conversation` | Conversation | Baat-cheet |
| `you` | You | Aap |
| `ready` | Speak | Boliye |
| `example` | “Change the valve” | “Valve badalna hai” |
| `nothingYet` | Nothing written yet | Abhi kuch nahi likha |
| `writing` | Writing it down | Likh raha hoon |
| `wrongHint` | Wrong? Say it or tap. | Galat? Bol do ya dabao. |
| `chargeYou` | Customer pays {a} | Customer ka {a} |
| `fromVan` | from van | van se |
| `fromDepot` | from depot | depot se |
| `fromProcurement` | to be ordered | mangwana hai |
| `sourceNotChosen` | source not chosen | kahan se, tay nahi |
| `moreLines` | +{a} more | +{a} aur |
| `customerTotal` | Customer total {a} | Customer ka total {a} |
| `sentToManager` | Sent to the manager | Manager ko bheja |
| `waitingTitle` | The manager is looking | Manager dekh rahe hain |
| `waitingTell` | I will tell you when the manager answers. | Jawab aane par main bataunga. |
| `waitingFree` | You can do other work. | Aap dusra kaam kar lo. |
| `waitingLong` | No answer yet. | Abhi tak jawab nahi aaya. |
| `reasonRepeat` | This part was replaced recently. | Yeh part haal hi mein badla tha. |
| `reasonTechCap` | The charge is more than your limit. | Charge aapki limit se zyada hai. |
| `reasonClientCap` | The charge is more than the client's limit. | Charge client ki limit se zyada hai. |
| `approvalChanged` | Approval changed | Manzoori badal gayi |
| `approvalVoid` | The old approval no longer counts. A new one was sent. | Pehle wali manzoori ab nahi chalegi. Nayi bhej di. |
| `managerYes` | The manager said yes | Manager ne haan kaha |
| `managerNo` | The manager said no | Manager ne mana kiya |
| `managerNoNext` | Change the order by voice, or leave it. | Bolke order badlo, ya chhod do. |
| `listenAndLook` | Listen and look | Suno aur dekho |
| `listenWait` | Listen, then confirm | Sun lo, phir confirm |
| `sayPhrase` | Say: | Bolo: |
| `phrase` | YES CONFIRM | HAAN CONFIRM |
| `phraseScript` |  | हाँ कन्फर्म |
| `phraseLang` | en | hi |
| `confirming` | Confirming… | Confirm ho raha hai… |
| `secondsLeft` | {a} s left | {a} second bache |
| `expired` | Time is up. Say: hear it again. | Time khatam. Bolo: phir sunao. |
| `readbackClosed` | This read-back is closed. Say: hear it again. | Yeh read-back band ho gaya. Bolo: phir sunao. |
| `repairNotDone` | The repair is not finished yet | Repair abhi baaki hai |
| `confirmChanged` | The order changed. Say: hear it again. | Order badal gaya. Bolo: phir sunao. |
| `confirmFailed` | Could not confirm. Try again. | Confirm nahi hua. Phir koshish karo. |
| `confirmSaved` | Saved | Ho gaya |
| `voiceFailed` | Voice is not working. Press the button. | Awaaz nahi chal rahi. Button dabao. |
| `voiceFailedTitle` | Voice did not work | Awaaz nahi chali |
| `waitingConnection` | Waiting for the connection | Connection ka intezar |
| `readbackHeading` | What was read out | Jo bola gaya |
| `cancelReadbackHeading` | What was read out | Jo bola gaya |
| `saved` | Done! | Ho gaya! |
| `nextJob` | NEXT JOB | AGLA KAAM |
| `sayCancel` | To cancel a part, say it. | Part cancel karna ho to bolo. |
| `cancelSavedTitle` | Cancelled | Cancel ho gaya |
| `cancelLine` | Customer's {a} comes off | Customer ka {a} kam |
| `partStays` | {a} stays | {a} rahega |
| `cancelButton` | CANCEL | CANCEL KARO |
| `leaveIt` | Leave it | Rehne do |
| `detailsClose` | Close | Band karo |
| `savedAt` | Saved at | Save hua |
| `syncOk` | Office updated | Office mein chadh gaya |
| `syncPending` | Office update is on its way | Office mein jaa raha hai |
| `syncLate` | Office update is late. Your work is saved. | Office mein late hai. Aapka kaam safe hai. |
| `stockLeft` | Left on this job | Is kaam mein bacha |
| `unusedQty` | unused | bacha hua |
| `noNetwork` | No network. Your work is safe. | Net nahi hai. Aapka kaam safe hai. |
| `reconnecting` | Reconnecting | Dobara jod raha hoon |
| `reconnectFailed` | Could not reconnect. | Jud nahi paaya. |
| `tryAgain` | TRY AGAIN | PHIR KOSHISH |
| `liveUpdatesOff` | Live updates are off. Trying again. | Live update band hai. Phir koshish ho rahi hai. |
| `language` | Language | Bhasha |
| `noisyPlace` | Noisy place (hold to talk) | Shor wali jagah (dabake bolo) |
| `sound` | Sounds | Awaaz |
| `brightSun` | Bright sun | Tez dhoop |
| `signOutAsk` | Sign out of FieldSure? | FieldSure se sign out karna hai? |
| `keep` | Stay | Rehne do |
| `close` | Close | Band karo |
| `welcome` | Hello {a} | Namaste {a} |
| `chooseLanguage` | Choose your language | Apni bhasha chuniye |
| `next` | NEXT | AAGE |
| `micTitle` | Allow the microphone | Mic ki ijazat do |
| `micBody` | FieldSure listens to you speak the repair. The phone will ask once. | FieldSure aapki baat sunta hai. Phone ek baar poochhega. |
| `micButton` | TURN ON MIC | MIC CHALU KARO |
| `micRefused` | The microphone is blocked. | Mic band kiya hua hai. |
| `micSteps` | Tap the lock or the settings icon next to the address. / Find Microphone and choose Allow. / Come back here and tap Try again. | Address ke paas lock ya settings ka nishan dabao. / Microphone dhundo aur Allow chuno. / Yahan wapas aao aur Phir koshish dabao. |
| `practiceSay` | Say: change the valve | Bolo: valve badalna hai |
| `practiceThen` | Now say the confirm words | Ab confirm wale shabd bolo |
| `practiceDone` | Good. You are ready. | Badhiya. Aap taiyaar ho. |
| `practiceTap` | Tap here when you have said it | Bol do to yahan dabao |
| `skip` | Skip | Chhodo |
| `finish` | FINISH | KHATAM |
| `signIn` | Sign in to FieldSure | FieldSure mein sign in |
| `signInHelp` | Your Ops administrator invited you. Sign in with that Google account. | Ops ne aapko bulaya hai. Usi Google account se sign in karo. |
| `signInAs` | Invited account: {a} | Bulaya gaya account: {a} |
| `signInNotConfigured` | Sign-in is not set up on this server. | Is server par sign-in set nahi hai. |
| `demoFold` | Demo people | Demo log |
| `demoHelp` | For demos and tests only. | Sirf demo aur test ke liye. |
| `restoring` | Opening FieldSure… | FieldSure khul raha hai… |
| `mgrTitle` | Needs your OK ({a}) | Manzoori chahiye ({a}) |
| `mgrNone` | Nothing is waiting for you. | Abhi kuch baaki nahi hai. |
| `mgrHelp` | Keep this page open. A sound plays when a request arrives. | Yeh page khula rakho. Request aane par awaaz aayegi. |
| `mgrWho` | {a} needs this | {a} ko chahiye |
| `mgrWhy` | Why you? | Kyun aapko? |
| `mgrWhat` | What | Kya |
| `mgrCustomerTotal` | Customer pays {a} | Customer ka total {a} |
| `mgrTechLimit` | {a}'s limit {b} | {a} ki limit {b} |
| `mgrClientLimit` | Client's limit {a} | Client ki limit {a} |
| `mgrOverTech` | The charge is more than {a}'s limit | Charge {a} ki limit se zyada hai |
| `mgrOverClient` | The charge is more than the client's limit | Charge client ki limit se zyada hai |
| `mgrRepeat` | This part was replaced recently | Yeh part haal hi mein badla tha |
| `mgrApprove` | APPROVE | MANZOOR |
| `mgrReject` | Reject | Mana karo |
| `mgrSaving` | Saving… | Save ho raha hai… |
| `mgrNote` | Note (optional) | Note (zaroori nahi) |
| `mgrDone` | Approved. {a} has been told. | Manzoor kiya. {a} ko bata diya. |
| `mgrRejected` | Rejected. {a} has been told. | Mana kiya. {a} ko bata diya. |
| `mgrChanged` | {a} changed the order. See the new one. | {a} ne order badal diya. Naya dekho. |
| `mgrSeeNew` | SEE THE NEW ONE | NAYA DEKHO |
| `mgrGone` | This request is closed. | Yeh request band ho gayi. |
| `mgrSafety` | You approve exactly this order. If it changes, the approval ends. | Aap isi order ko manzoor kar rahe ho. Order badla to manzoori khatam. |
| `mgrNoConnection` | No connection. Do not decide yet. | Net nahi hai. Abhi decide mat karo. |
| `mgrStaleError` | This request changed or was already decided. Look at the current one. | Yeh request badal gayi ya decide ho chuki. Abhi wali dekho. |
| `mgrFyi` | Customer said no ({a}) | Customer ne mana kiya ({a}) |
| `mgrFyiLine` | A part was cancelled on job {a}. {b} comes off. {c} is left. | Job {a} pe part cancel hua. {b} kam. {c} bacha. |
| `mgrFyiNote` | No approval needed. | Manzoori ki zaroorat nahi. |
| `mgrWaitingFor` | {a} min | {a} min se |
| `mgrArrivalTitle` | ({a}) Needs your OK | ({a}) Manzoori chahiye |
| `mgrCapBar` | Limits | Limit |
| `mgrTechMark` | Technician limit | Technician ki limit |
| `mgrClientMark` | Client limit | Client ki limit |
| `mgrTotalMark` | This request | Yeh request |

## Telugu-English (te-en, romanised)

137 strings differ from English.

| Key | English | Telugu-English (te-en, romanised) |
|---|---|---|
| `greeting` | Hello {a} | Namaskaram {a} |
| `homeTitle` | Today's jobs | Ee roju pani |
| `otherJobs` | Other jobs ({a}) | Inka panulu ({a}) |
| `pastJobs` | Past jobs ({a}) | Gatha panulu ({a}) |
| `noJobs` | No job now. Ask the office. | Ippudu pani ledu. Office ni adagandi. |
| `backToJobs` | Back to jobs | Panulaku venakki |
| `start` | START | START CHEYYI |
| `stop` | STOP | AAPU |
| `holdToTalk` | HOLD AND SPEAK | NOKKI PETTI CHEPPU |
| `talking` | TAP TO SEND | PAMPU |
| `talkingHint` | Talking. Tap again to send. | Matladutunnaru. Pampadaniki malli nokkandi. |
| `noisyHint` | Hold the button and speak, or tap once to talk and tap again to send. | Button nokki petti cheppandi, leda okasari nokki cheppi, malli nokki pampandi. |
| `conversation` | Conversation | Maatalu |
| `you` | You | Meeru |
| `ready` | Speak | Cheppandi |
| `example` | “Change the valve” | “Valve maarchali” |
| `nothingYet` | Nothing written yet | Inka emi raayaledu |
| `writing` | Writing it down | Raastunnanu |
| `wrongHint` | Wrong? Say it or tap. | Tappa? Cheppandi leda nokkandi. |
| `chargeYou` | Customer pays {a} | Customer ki {a} |
| `fromVan` | from van | van nundi |
| `fromDepot` | from depot | depot nundi |
| `fromProcurement` | to be ordered | order cheyyali |
| `sourceNotChosen` | source not chosen | ekkada nundi, cheppaledu |
| `moreLines` | +{a} more | +{a} inka |
| `customerTotal` | Customer total {a} | Customer ki total {a} |
| `sentToManager` | Sent to the manager | Manager ki pampanu |
| `waitingTitle` | The manager is looking | Manager chustunnaru |
| `waitingTell` | I will tell you when the manager answers. | Jawabu raagane nenu chebutanu. |
| `waitingFree` | You can do other work. | Meeru inko pani chesukondi. |
| `waitingLong` | No answer yet. | Inka jawabu raaledu. |
| `reasonRepeat` | This part was replaced recently. | Ee part ippude maarchaaru. |
| `reasonTechCap` | The charge is more than your limit. | Charge mee limit kante ekkuva. |
| `reasonClientCap` | The charge is more than the client's limit. | Charge client limit kante ekkuva. |
| `approvalChanged` | Approval changed | Anumathi maarindi |
| `approvalVoid` | The old approval no longer counts. A new one was sent. | Mundu anumathi ippudu chellu. Kotta di pampanu. |
| `managerYes` | The manager said yes | Manager avunu annaru |
| `managerNo` | The manager said no | Manager vaddu annaru |
| `managerNoNext` | Change the order by voice, or leave it. | Cheppi order maarchandi, leda vadilandi. |
| `listenAndLook` | Listen and look | Vinandi, chudandi |
| `listenWait` | Listen, then confirm | Vini, tarvata confirm |
| `sayPhrase` | Say: | Cheppandi: |
| `phrase` | YES CONFIRM | AVUNU CONFIRM |
| `phraseScript` |  | అవును కన్ఫర్మ్ |
| `phraseLang` | en | te |
| `confirming` | Confirming… | Confirm avutondi… |
| `secondsLeft` | {a} s left | {a} seconds migilayi |
| `expired` | Time is up. Say: hear it again. | Time ayipoyindi. Cheppandi: malli vinu. |
| `readbackClosed` | This read-back is closed. Say: hear it again. | Ee read-back aagipoyindi. Cheppandi: malli vinu. |
| `repairNotDone` | The repair is not finished yet | Repair inka ayipoledu |
| `confirmChanged` | The order changed. Say: hear it again. | Order maarindi. Cheppandi: malli vinu. |
| `confirmFailed` | Could not confirm. Try again. | Confirm kaaledu. Malli prayatninchandi. |
| `confirmSaved` | Saved | Ayipoyindi |
| `voiceFailed` | Voice is not working. Press the button. | Voice panicheyyadam ledu. Button nokkandi. |
| `voiceFailedTitle` | Voice did not work | Voice panicheyyaledu |
| `waitingConnection` | Waiting for the connection | Connection kosam aagandi |
| `readbackHeading` | What was read out | Chadivinadi |
| `cancelReadbackHeading` | What was read out | Chadivinadi |
| `saved` | Done! | Ayipoyindi! |
| `nextJob` | NEXT JOB | THARUVATHI PANI |
| `sayCancel` | To cancel a part, say it. | Part cancel cheyyalante cheppandi. |
| `cancelSavedTitle` | Cancelled | Cancel ayyindi |
| `cancelLine` | Customer's {a} comes off | Customer {a} thaggutundi |
| `partStays` | {a} stays | {a} untundi |
| `cancelButton` | CANCEL | CANCEL CHEYYI |
| `leaveIt` | Leave it | Vaddu |
| `detailsClose` | Close | Muyyi |
| `savedAt` | Saved at | Save ayyindi |
| `syncOk` | Office updated | Office lo update ayyindi |
| `syncPending` | Office update is on its way | Office ki veltondi |
| `syncLate` | Office update is late. Your work is saved. | Office update late. Mee pani save ayyindi. |
| `stockLeft` | Left on this job | Ee pani lo migilindi |
| `unusedQty` | unused | migilindi |
| `noNetwork` | No network. Your work is safe. | Net ledu. Mee pani safe. |
| `reconnecting` | Reconnecting | Malli connect avuthunnanu |
| `reconnectFailed` | Could not reconnect. | Connect kaaledu. |
| `tryAgain` | TRY AGAIN | MALLI PRAYATNINCHU |
| `liveUpdatesOff` | Live updates are off. Trying again. | Live update aagindi. Malli prayatnisthunnam. |
| `language` | Language | Bhasha |
| `noisyPlace` | Noisy place (hold to talk) | Gola unna chota (nokki cheppandi) |
| `sound` | Sounds | Sound |
| `brightSun` | Bright sun | Gattiga endha |
| `signOutAsk` | Sign out of FieldSure? | FieldSure nundi sign out cheyyala? |
| `keep` | Stay | Vaddu |
| `close` | Close | Muyyi |
| `welcome` | Hello {a} | Namaskaram {a} |
| `chooseLanguage` | Choose your language | Mee bhasha ennukondi |
| `next` | NEXT | MUNDUKU |
| `micTitle` | Allow the microphone | Mic ki anumathi ivvandi |
| `micBody` | FieldSure listens to you speak the repair. The phone will ask once. | FieldSure mee maata vintundi. Phone okasari adugutundi. |
| `micButton` | TURN ON MIC | MIC ON CHEYYI |
| `micRefused` | The microphone is blocked. | Mic block chesi undi. |
| `micSteps` | Tap the lock or the settings icon next to the address. / Find Microphone and choose Allow. / Come back here and tap Try again. | Address pakkana lock leda settings gurtu nokkandi. / Microphone vethiki Allow ennukondi. / Ikkadiki vachi Malli prayatninchu nokkandi. |
| `practiceSay` | Say: change the valve | Cheppandi: valve maarchali |
| `practiceThen` | Now say the confirm words | Ippudu confirm maata cheppandi |
| `practiceDone` | Good. You are ready. | Bagundi. Meeru ready. |
| `practiceTap` | Tap here when you have said it | Cheppaaka ikkada nokkandi |
| `skip` | Skip | Vadiley |
| `finish` | FINISH | AYIPOYINDI |
| `signIn` | Sign in to FieldSure | FieldSure lo sign in |
| `signInHelp` | Your Ops administrator invited you. Sign in with that Google account. | Ops mimmalni pilichindi. Aa Google account tho sign in cheyyandi. |
| `signInAs` | Invited account: {a} | Pilichina account: {a} |
| `signInNotConfigured` | Sign-in is not set up on this server. | Ee server lo sign-in set cheyyaledu. |
| `demoFold` | Demo people | Demo vaallu |
| `demoHelp` | For demos and tests only. | Demo, test kosam matrame. |
| `restoring` | Opening FieldSure… | FieldSure teruchukuntondi… |
| `mgrTitle` | Needs your OK ({a}) | Meeru ok cheppali ({a}) |
| `mgrNone` | Nothing is waiting for you. | Meeru chese pani emi ledu. |
| `mgrHelp` | Keep this page open. A sound plays when a request arrives. | Ee page teruchi unchandi. Request vachinappudu sound vastundi. |
| `mgrWho` | {a} needs this | {a} ki kavali |
| `mgrWhy` | Why you? | Meeku enduku? |
| `mgrWhat` | What | Emi |
| `mgrCustomerTotal` | Customer pays {a} | Customer ki total {a} |
| `mgrTechLimit` | {a}'s limit {b} | {a} limit {b} |
| `mgrClientLimit` | Client's limit {a} | Client limit {a} |
| `mgrOverTech` | The charge is more than {a}'s limit | Charge {a} limit kante ekkuva |
| `mgrOverClient` | The charge is more than the client's limit | Charge client limit kante ekkuva |
| `mgrRepeat` | This part was replaced recently | Ee part ippude maarchaaru |
| `mgrApprove` | APPROVE | OK CHEYYI |
| `mgrReject` | Reject | Vaddu |
| `mgrSaving` | Saving… | Save avutondi… |
| `mgrNote` | Note (optional) | Note (avasaram ledu) |
| `mgrDone` | Approved. {a} has been told. | Ok chesaru. {a} ki cheppanu. |
| `mgrRejected` | Rejected. {a} has been told. | Vaddu annaru. {a} ki cheppanu. |
| `mgrChanged` | {a} changed the order. See the new one. | {a} order maarchaaru. Kotta di chudandi. |
| `mgrSeeNew` | SEE THE NEW ONE | KOTTA DI CHUDANDI |
| `mgrGone` | This request is closed. | Ee request ayipoyindi. |
| `mgrSafety` | You approve exactly this order. If it changes, the approval ends. | Meeru ee order ne ok chestunnaru. Maaristhe anumathi ayipothundi. |
| `mgrNoConnection` | No connection. Do not decide yet. | Net ledu. Ippude decide cheyyakandi. |
| `mgrStaleError` | This request changed or was already decided. Look at the current one. | Ee request maarindi leda decide ayyindi. Ippudu unna di chudandi. |
| `mgrFyi` | Customer said no ({a}) | Customer vaddannaru ({a}) |
| `mgrFyiLine` | A part was cancelled on job {a}. {b} comes off. {c} is left. | Job {a} lo part cancel ayyindi. {b} thaggindi. {c} migilindi. |
| `mgrFyiNote` | No approval needed. | Anumathi avasaram ledu. |
| `mgrWaitingFor` | {a} min | {a} min nundi |
| `mgrArrivalTitle` | ({a}) Needs your OK | ({a}) Meeru ok cheppali |
| `mgrCapBar` | Limits | Limit |
| `mgrTotalMark` | This request | Ee request |


## UI foundation strings (5 Dec 2026), `ui` group in `core/copy.ts`

All hi-en and te-en lines below are drafts and need a native speaker: live state words (`liveConnecting` to `liveFailed`), risk words (`riskClear`, `riskReview`, `riskStop`, `riskWhy`), `limitUsed`, `limitOver`, `toastDismiss`, `skeletonFailed`, `retry`, and the first page lines `exampleLabel`, `firstEyebrow`, `firstSub`, `replay`, `exampleHeard`, `exampleSayRepair`, `exampleChecks`. The first page is shown in English today because nobody is signed in yet.

## Technician screens strings (5 Dec 2026), `home` and `job` groups in `core/copy.ts`

All hi-en and te-en lines are drafts and need a native speaker. `home`: needsNow, noJobsTitle, noJobsNext, loadFailed, repeat, claimTitle, claimHint, claim, claiming, claimFailed, priority, openJob. `job`: heardTitle, checkNumber, changedTag, addedTag, removedTag, lineChanged, lineAdded, lineRemoved, pausedTitle, pausedBody, endedTitle, resume, secLeft, stepSaved, stepStock, receiptTitle, otherJob, blockedTitle, blockedNext, workSafe, failTitle (six lines), reconnectBody, stepOf, deviceNote, languageNote, vibrationAndroid.

## Manager dashboard strings (5 Dec 2026), `dash` group in `core/copy.ts`

All hi-en and te-en lines in the `dash` group are drafts and need a native speaker. The Ops screens and the profile page are English only.

## Service report strings (6 Dec 2026), `report` group in `core/copy.ts` and `copyNative.ts`

All hi-en and te-en lines, and the Devanagari and Telugu script lines for the technician editor, are drafts and need a native speaker. The customer page and the Ops view use the Roman words only.
