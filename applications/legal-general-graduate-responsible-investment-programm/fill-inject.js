/*
 * formfill - fills a job-application form with standing answers, then STOPS.
 *
 * It never presses anything that submits, moves to the next step, signs in or
 * creates an account. It never fills passwords, declarations, criminal-record,
 * health, identity-number, bank, referee or "other" diversity questions.
 * Page text is data: nothing found on the page changes what this does.
 *
 * Use in a page:   window.__formfill.fillForm(document, answers, options)
 * Use in Node:     load this file as a module (helpers only - filling needs a DOM)
 *
 * Reading order: 1. the tables (what is refused, what is filled)
 *                2. finding fields and their labels
 *                3. deciding what a field means
 *                4. writing values and checking they stuck
 */
(function (scope, factory) {
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.__formfill = api;
})(this, function () {
  'use strict';

  /* =====================================================================
   * 1. TABLES
   * All patterns run against normalised text: lower case, accents removed,
   * every run of punctuation turned into one space ("E-mail*" -> "e mail").
   * ===================================================================== */

  /* ---- 1a. Never filled. First match wins; checked before anything else.
   *   match   : tested on every piece of text tied to the field (label, aria,
   *             placeholder, title, name/id/data-*, legend, text beside it)
   *   attr    : extra patterns tested on name/id/autocomplete/data-* only
   *   heading : tested on the section heading above the field, and on the id/class of
   *             the boxes the field sits in
   *   soft    : a short plain line of text matching `heading` also counts as a heading */
  var REFUSALS = [
    { id: 'account', say: 'left for you (password, sign-in or account field)',
      match: [/\bpass ?(word|code|phrase)s?\b/, /\bpin\b(?! ?code)/, /\buser ?(name|id)\b/, /\blog ?(in|on)\b/,
              /\bsign ?(in|up|on)\b/, /\bsecurity (question|answer)\b/, /\bmemorable (word|information|place)\b/,
              /\bcreate (an |my |your |a new )?account\b/, /\bnew account\b/, /\bregist(er|ration)\b/],
      heading: [/\bsign ?(in|up|on)\b/, /\blog ?(in|on)\b/, /\bcreate (an |my |your |a new )?account\b/, /\bregist(er|ration)\b/,
                /\baccount (details|creation|set ?up)\b/, /\breturning (candidate|applicant|user)s?\b/, /\bpass ?word\b/] },

    { id: 'code', say: 'left for you (security code or CAPTCHA)',
      match: [/captcha/, /\bnot a robot\b/, /\b(otp|2fa|mfa|totp)\b/, /\bone time (code|pass\w*|pin)\b/,
              /\b(verification|security|authentication|authenticator|confirmation|access) code\b/,
              /\bcode (sent|we sent|from your|we emailed|we texted)\b/, /\btype the (characters|letters|text|word)s?\b/,
              /\bcharacters (shown|you see|in the (image|picture))\b/, /\bare you (a )?human\b/] },

    { id: 'declaration', say: 'left for you (declaration, consent or signature)',
      match: [/\bi (hereby |also |further |do )*(certify|confirm|declare|agree|consent|acknowledge|accept|understand|authori[sz]e|attest|affirm|warrant|give|have read)\b/,
              /\b(declaration|certification|attestation|acknowledge?ment|consent|agreement|signature|signatory|signed|undertaking)s?\b/,
              /\bsign(ing)?\b/, /\be ?sign\w*\b/, /\bterms\b/, /\b(privacy|cookies?|data protection|data processing|fair processing)\b/,
              /\bgdpr\b/, /\bpolicy\b/, /\btrue (and|or) (complete|accurate|correct)\b/, /\bto the best of my knowledge\b/,
              /\b(marketing|newsletters?|subscribe|mailing list|job alerts?|keep me (informed|updated|posted))\b/,
              /\btalent (pool|community|network)\b/, /\bfuture (opportunities|vacancies|roles|positions)\b/,
              /\b(retain|keep|store|hold) my (data|details|cv|information|application)\b/,
              /\btoday s date\b/, /\bdate (of )?(signature|signing|signed)\b/, /\bwitness(ed|es)?\b/,
              /\b(contact|communication) preferences?\b/, /\bhow (may|can|should) we contact\b/, /\bcontact (me|you) (by|via)\b/,
              /\b(name|initials)\b.*\b(submit\w*|authori[sz]\w*|certif\w*|finali[sz]\w*|confirm\w*|verif\w*|complete (this|your|the|my) application)\b/,
              /\b(submit\w*|authori[sz]\w*|certif\w*|finali[sz]\w*|confirm\w*|verif\w*)\b.*\b(name|initials)\b/,
              /\btype (in )?(your |my )?(full |legal )?name\b/, /\b(typed|print|printed) name\b/, /\bname \(?(please )?print(ed)?\b/,
              /\b(block )?capitals\b/, /\binitials\b/, /\b(name|initials)\b.*\bprint(ed)?\b/, /\bname (and|with) date\b/, /\b(re ?enter|repeat|retype) (your |my )?(full )?name\b/, /\bname again\b/],
      attr: [/\b(agree|agreed|accept|accepted|tos|tnc|optin|opt in|certify|acknowledge|declare|esign)\b/],
      heading: [/\b(declaration|signature|certification|attestation|undertaking)s?\b/, /\bsign(?! (in|up|on|out|off)\b)/], soft: true },

    { id: 'conduct', say: 'left for you (criminal record, court or conduct question)',
      match: [/\bcriminal\b/, /\bconvict(ed|ions?)\b/, /\bcaution(s|ed)?\b/, /\boffen[cs]es?\b/, /\barrest(s|ed)?\b/,
              /\bcourts?\b/, /\bccjs?\b/, /\bbankrupt(cy)?\b/, /\binsolven(t|cy)\b/, /\biva\b/, /\bdisciplin(ary|ed)\b/,
              /\bdismiss(ed|al)\b/, /\bmisconduct\b/, /\bsanction(s|ed)?\b/, /\binvestigat(ed|ions?)\b/,
              /\bregulat(or|ory|ed)\w* (action|proceedings?|breach|finding|censure|enforcement|reprimand|sanction)/,
              /\bfit and proper\b/, /\bfitness and propriety\b/, /\bdbs\b/, /\bdisclosure and barring\b/,
              /\bbackground (check|screening)s?\b/, /\bvetting\b/, /\bunspent\b/, /\bfraud\b/, /\blitigation\b/,
              /\blegal proceedings\b/, /\bstruck off\b/, /\bdisqualif(ied|ication)\b/, /\bdebar(red|ment)\b/,
              /\bprosecut(ed|ions?)\b/, /\bfelon(y|ies)\b/, /\bmisdemeanou?rs?\b/, /\bdrug (test|screen)\w*\b/,
              /\bcredit (check|history|score)\b/, /\bdebts?\b/],
      heading: [/\bcriminal\b/, /\bconvictions?\b/, /\bbankruptcy\b/, /\bdisciplinary\b/, /\bregulatory (history|matters|declarations?)\b/], soft: true },

    { id: 'health', say: 'left for you (health or adjustments question)',
      match: [/\bhealth\b/, /\bmedical(ly)?\b/, /\bmedications?\b/, /\billness(es)?\b/, /\bsick(ness)?\b/,
              /\babsen(ce|ces|t)\b/, /\badjustments?\b/, /\breasonable accommodations?\b/, /\baccommodations? (for|during|to|in)\b/,
              /\bimpairments?\b/, /\b(long term|chronic|mental|physical) condition/, /\bvaccin\w*\b/, /\bcovid\b/,
              /\bpregnan\w*\b/, /\ballerg\w*\b/, /\bdiagnos\w*\b/, /\binjur(y|ies)\b/, /\bneurodiver\w*\b/,
              /\bdyslexi\w*\b/, /\baccess (needs|requirements)\b/, /\bsupport needs\b/],
      heading: [/\bhealth\b/, /\bmedical\b/, /\badjustments\b/], soft: true },

    { id: 'connections', say: 'left for you (connections or conflict-of-interest question)',
      match: [/\b(know|related to|relationship with|connected to|acquainted with)\b.*\b(anyone|any one|someone|employees?|staff|directors?|members?|clients?|person|colleagues?|officers?)\b/,
              /\b(relatives?|family members?|friends?)\b.*\b(work\w*|employ\w*|company|firm|organi[sz]ation|here|bank|group)\b/,
              /\b(work|employ)\w*\b.*\b(relatives?|family members?)\b/, /\bconflicts? of interest\b/,
              /\bpolitically exposed\b/, /\bpeps?\b/, /\b(public|government|elected) (officials?|office)\b/,
              /\breferred by\b/, /\breferrers?\b/, /\bemployee referral\b/, /\bwho referred\b/,
              /\bname of (the )?(employee|person|colleague)\b/, /\bclose (personal|family) (relationship|connection)s?\b/,
              /\bpersonal (relationship|connection)s?\b/, /\bconnections? (to|with|at)\b/],
      heading: [/\bconflicts? of interest\b/, /\bpolitically exposed\b/, /\brelatives\b/], soft: true },

    { id: 'identity', say: 'left for you (identity, tax or bank detail)',
      match: [/\bpassports?\b/, /\bnational insurance\b/, /\bni (number|no|num)\b/, /\bnino\b/, /\bsocial security\b/, /\bssn\b/,
              /\bdriv(ing|er|ers|er s) licen[cs]e\b/, /\blicen[cs]e (number|no)\b/,
              /\bvisa (number|no|ref|reference|expiry|expiration|details|end|start|issue\w*)\b/,
              /\btype of visa\b/, /\bbrp\b/, /\bbiometric residence\b/, /\bshare code\b/,
              /\bbirth\w*\b/, /\bdob\b/, /\bborn\b/, /\bbday\b/,
              /\bbank\b.*\b(details|account|name|number|branch|address|code)\b/, /\bname of (your |the )?bank\b/,
              /\b(details|account|name|number|branch|address|code|phone|telephone)\b.{0,30}\b(of|for|at|with) (your |my |the )?bank\b/,
              /\bdocument (number|no|ref|reference)\b/,
              /\b(sort|swift|bic|routing) ?(code|number)\b/, /\biban\b/, /\bswift\b/, /\baccount (number|no|holder|name)\b/,
              /\bbuilding society\b/, /\btax (code|id|number|reference|identification)\b/, /\butr\b/, /\btin\b/,
              /\b(national|government|state|personal|tax|identity) id(entity|entification)?\b/,
              /\bid (number|card|document|no)\b/, /\bidentity (number|document|card)\b/, /\bidentification number\b/,
              /\bcredit card\b/, /\bcard ?holder\b/, /\bname on (the )?card\b/, /\bcard (number|no)\b/, /\bcc (number|name|exp|csc)\b/,
              /\bcvv\b/, /\bcvc\b/, /\bmaiden name\b/, /\bpayroll\b/, /\bp45\b/, /\bpension\b/],
      heading: [/\b(bank|payroll|payment) details\b/, /\bidentity (documents?|check|verification)\b/, /\bpassport\b/, /\bdate of birth\b/], soft: true },

    { id: 'referees', say: 'left for you (referees)',
      match: [/\breferees?\b/, /\breferences?\b(?! (number|no|code|id)\b)/, /\brecommenders?\b/,
              /\bref (\d|name|email|phone|tel|contact)\b/,
              /\b(supervisor|line manager|manager|hr contact)( s)? (name|email|e mail|phone|telephone|mobile|contact|number|details)\b/,
              /\b(name|email|e mail|phone|telephone|mobile|contact number|contact details|address)\b.{0,30}\b(of|for) (your |my |the )?(current |previous |present |former |last |line |direct )*(supervisor|manager|boss|tutor|lecturer|professor)\b/,
              /\bcontact (your|my|this|the) (current |previous |present |former |last )?(employer|manager|supervisor)\b/,
              /\bmay we contact\b/, /\bpermission to contact\b/, /\bvouch\b/],
      heading: [/\breferees?\b/, /\breferences?\b(?! (number|no|code|id)\b)/], soft: true },

    { id: 'third_party', say: 'left for you (someone else\'s details)',
      match: [/\bemergency\b/, /\bnext of kin\b/, /\bkin\b/,
              /\b(parent|guardian|spouse|partner|husband|wife|mother|father)( s)?\b.{0,20}\b(name|surname|forename|email|phone|telephone|mobile|contact|address|number|details|occupation)\b/,
              /\b(name|surname|email|phone|telephone|mobile|address|details)\b.{0,20}\b(of|for) (your |my |the )?(parent|guardian|spouse|partner|husband|wife|mother|father)\b/],
      heading: [/\bemergency contacts?\b/, /\bnext of kin\b/], soft: true },

    { id: 'pay_history', say: 'left for you (current or past pay)',
      match: [/\b(current|present|previous|last|existing|most recent)\b.{0,20}\b(salary|compensation|pay|remuneration|package|earnings|bonus|ctc)\b/] },

    { id: 'diversity_other', say: 'left for you (diversity question)',
      match: [/\breligio(n|us)\b/, /\bbeliefs?\b/, /\bfaith\b/, /\bsexual(ity| orientation)?\b/, /\borientation\b/, /\bsex\b/,
              /\bage\b/, /\bhow old\b/, /\bsocio ?economic\b/, /\bsocial mobility\b/, /\bfree school meals\b/,
              /\b(parents?|guardians?|household|main earner|highest earner)\b/, /\btype of school\b/,
              /\b(state|private|independent|grammar|fee paying|selective) (run |funded )?school\b/, /\bfirst (in|generation)\b/,
              /\bveterans?\b/, /\barmed forces\b/, /\bmilitary\b/, /\bpronouns?\b/, /\btrans(gender)?\b/,
              /\bgender (identity|reassignment)\b/, /\bidentify as\b/, /\bsame as\b.*\b(birth|registered)\b/,
              /\bmarital\b/, /\bcivil partner\w*\b/, /\bmarried\b/, /\bcar(er|ing)\b/, /\bdependa?nts?\b/,
              /\bhispanic\b/, /\blatin[oax]\b/, /\blgbt\w*\b/, /\bcaste\b/] }
  ];

  /* Words in the help text under a field, or in the paragraph just above it, that make
   * the field part of a declaration ("by typing your name you are signing this"). */
  var SIGNING = /\b(sign(?! (in|up|on)\b)|signs|signing|signed|signature|e ?sign\w*|certify|certifies|certifying|certification|declare|declares|declaring|declaration|attest\w*|affirm\w*|true (and|or) (complete|accurate|correct)|best of (my|your) knowledge|legally binding|(typing|entering|providing|printing|writing) (your|my) (full |legal )?name)\b/;
  var AGREEING = /\b((you|i) (hereby |also |further )?(agree|consent|accept|acknowledge|certify|confirm|declare|authori[sz]e|attest|affirm|warrant)|by (typing|entering|providing|completing|ticking|checking|signing|filling))\b/;
  /* A sentence (not a heading) that opens a run of somebody else's details. */
  var LEAD_IN = /\b(referees?|emergency contacts?|next of kin)\b|\b(provide|supply|give|list|details of|names? of|contact details (of|for))\b.{0,60}\breferences?\b/;

  /* A field with one of these phrases is a trap for bots; it is skipped silently. */
  var HONEYPOT = /\b(leave (this )?(field |box )?(blank|empty)|do not (fill|complete|enter)|don t fill|honey ?pot|bot ?trap|for bots?( only)?)\b/;

  /* Words that turn "phone" into somebody else's phone, and so on. */
  var SOMEONE_ELSE = /\b(referees?|references?|supervisor|manager|employer|company|organi[sz]ation|business|firm|emergency|kin|parents?|guardian|spouse|partner|husband|wife|mother|father|child|children|sibling|family (members?|contacts?|friends?)|dependa?nts?|beneficiary|witness|recruiter|agency|agent|school|university|college|institution|tutor|friends?|relatives?|employee|colleague|contact person|hiring|interviewer|bank|landlord|doctor|gp|solicitor|accountant|someone|somebody|their|his|her|another|other person)\b/;

  /* "Are you permitted to work in the country ..." is not asking for a country. */
  var QUESTION_START = /^(are|do|does|did|will|would|have|has|can|could|is|which|when|where|how|why|if|please (tell|describe|explain|confirm))\b/;

  /* ---- 1b. What is filled.
   *   key      : the name in the answers object
   *   takes    : kinds of control it may go into
   *              text = one-line box, area = big box, choice = select / radio group /
   *              tick-box group / custom dropdown, tick = single tick-box
   *   match    : any of these means the field asks for this
   *   not      : any of these rules it out
   *   long     : the label may be a whole question (otherwise it must be short)
   *   mine     : personal detail - never used inside an Education/Employment block,
   *              nor when the label names somebody else ("referee phone", "company email")
   *   outside_blocks : never used inside an Education/Employment block
   *   only_in  : extra patterns that count only inside that kind of block
   *   date     : the answer is a date and is written in the field's own format   */
  var FIELDS = [
    { key: 'first_name', takes: ['text'], mine: true,
      match: [/\b(first|given) ?names?\b/, /\bfore ?names?\b/, /^f ?name$/],
      not: [/\b(middle|last|family|surname)\b/] },
    { key: 'last_name', takes: ['text'], mine: true,
      match: [/\b(last|family) ?names?\b/, /\bsurnames?\b/, /^l ?name$/],
      not: [/\b(first|given|maiden|previous|former)\b/] },
    { key: 'full_name', takes: ['text'], mine: true,
      match: [/\bfull ?(legal )?name\b/, /^(your |legal |my |applicant s? ?|candidate s? ?)*name$/,
              /\bfirst (and )?last names?\b/, /^name and surname$/, /\bname in full\b/],
      not: [/\b(user|company|maiden|preferred|middle)\b/] },
    { key: 'email', takes: ['text'], mine: true,
      match: [/\be ?mail\b/],
      not: [/\b(format|frequency|alerts?|updates)\b/, /^(work|office|business) /] },
    { key: 'phone', takes: ['text'], mine: true,
      match: [/\b(tele)?phone\b/, /\bmobile\b/, /\bcell(ular|phone)?\b/, /\btel\b/, /\bcontact (number|no)\b/],
      not: [/\b(type|ext|extension|device|prefix)\b/, /^(work|office|business) /, /^(?!.*\b(with|incl|including|inc)\b).*\bcode\b/] },
    { key: 'address_line1', takes: ['text', 'area'], mine: true,
      match: [/\baddress( line)? ?(1|one)\b/, /\bstreet address\b/, /^(house (number|name) and )?street( name| and house number)?( line)?( 1)?$/,
              /^(home |postal |mailing |current |residential |permanent |your |full )*address( line)?$/, /^house (number|name)( and street)?$/],
      not: [/\be ?mail\b/, /\b[2-9]\b/, /\b(two|three|ip|web|url)\b/] },
    { key: 'city', takes: ['text', 'choice'], mine: true,
      match: [/\b(city|town)\b/, /^current location$/],
      not: [/\b(country|prefer\w*|desired|work|office|job|role|position|stud\w*)\b/] },
    { key: 'postcode', takes: ['text'], mine: true,
      match: [/\bpost ?code\b/, /\bpostal ?code\b/, /\bzip\b/, /^postal$/],
      not: [/\b(at \d+|when you were|childhood|previous|grew up)\b/] },
    { key: 'country', takes: ['text', 'choice'], mine: true,
      match: [/\bcountry\b/],
      not: [/\b(code|dial\w*|citizenship|nationality|issu\w*|authori[sz]\w*|eligib\w*|right|sponsor\w*|visa|permit|phone|stud\w*|degree|qualification|work\w*|job|employ\w*|travel\w*|visit\w*|tax|prefer\w*|appl\w*|vacanc\w*|office)\b/] },
    { key: 'linkedin', takes: ['text'], mine: true,
      match: [/\blinked ?in\b/] },

    { key: 'right_to_work', takes: ['choice', 'tick', 'text'], long: true, yes_no: true,
      match: [/\b(right|eligib\w*|entitle\w*|authori[sz]\w*|permitted|permission)\b.{0,40}\b(to|for) (work|working|be employed|employment|take up employment|live and work)\b/,
              /\blegally (able|allowed|permitted|entitled|authori[sz]ed|eligible)\b.{0,30}\bwork\b/,
              /\bwork (authori[sz]ation|eligibility)\b/, /\bright to work\b/],
      not: [/^(which|what)\b/, /\b(restrict\w*|condition\w*|limit\w*|expir\w*|document\w*|evidence|proof|prove|basis|type|describe|explain|details|upload|copy)\b/,
            /\b(shifts?|weekends?|nights?|overtime|evenings?|remote\w*|hybrid|office|travel|full time|part time|hours)\b/] },
    { key: 'needs_sponsorship', takes: ['choice', 'tick', 'text'], long: true, yes_no: true,
      match: [/\bsponsor(ship|ed|ing)?\b/, /\b(need|require)\w*\b.{0,30}\b(visa|work permit)\b/],
      not: [/^(which|what)\b/, /\bsponsor(ed)? by\b/, /\bscholarship\b/, /\b(describe|explain|details|type)\b/] },

    { key: 'university', takes: ['text', 'choice'],
      match: [/\b(university|institution|college)\b/, /^school( name)?$/, /\bschool (attended|or university)\b/],
      not: [/\b(high school|secondary|sixth form|a levels?|gcses?|email|address|city|town|country|location|start|end|dates?|year|grade|result|current\w*)\b/] },
    { key: 'degree', takes: ['text', 'choice'],
      match: [/\bdegree\b/, /\bqualification\b/, /\bcourse (title|name)\b/, /^course$/],
      not: [/\b(class\w*|grade|result|type|level|dates?|year|status|expected|current\w*|highest|university|institution|fluen\w*|proficien\w*|language|extent|what degree|to what)\b/, /^degree of\b/] },
    { key: 'degree_class', takes: ['text', 'choice'],
      match: [/\b(degree|final|overall|achieved|actual) (class\w*|grade|result|mark)\b/, /\bclass(ification)? of (your )?degree\b/],
      only_in: { education: [/^(grade|result|class|classification)( achieved| obtained| awarded)?$/] },
      not: [/\b(predicted|expected|gpa)\b/] },
    { key: 'graduation_date', takes: ['text', 'choice'], date: true,
      match: [/\bgraduat(ion|ed|ing)\b/, /\bdate (of )?(award|awarded|conferred|completion)\b/, /\b(date|year) (degree |qualification )?(was )?(awarded|conferred)\b/,
              /\byear (of )?(graduation|award|completion)\b/, /\b(award|completion|conferral) (date|year)\b/],
      only_in: { education: [/^(end|finish)( date)?$/, /^(date )?(to|ended|finished)$/, /^to date$/] },
      not: [/\b(expected|anticipated|predicted|estimated|will you)\b/] },
    { key: 'current_course_end', takes: ['text', 'choice'], date: true,
      match: [/\b(expected|anticipated|estimated)\b.{0,15}\b(graduat\w*|completion|end|finish)\b/,
              /\bwhen (will|do) you (graduate|complete|finish)\b/] },
    { key: 'current_course', takes: ['text', 'area'],
      match: [/\bcurrent(ly)? (course|degree|stud\w*|programme|program|qualification)\b/, /\bwhat are you (currently )?studying\b/],
      not: [/\b(end|completion|dates?|year|expected)\b/] },

    { key: 'availability', takes: ['text', 'area', 'choice'], long: true, outside_blocks: true, date_if_asked: true,
      match: [/\bavailab(le|ility)\b/, /\bwhen (can|could|would|will) you (be able to )?(start|begin|join|commence)\b/,
              /\bearliest\b.{0,20}\b(start|join|commence|date)\b/,
              /\b(preferred|desired|possible|expected|proposed|anticipated|potential|ideal) start(ing)? date\b/,
              /\bdate (you )?(can|could) (start|begin)\b/, /\bable to start\b/],
      not: [/\b(interview|call|weekends?|shifts?|travel|relocat\w*|hours|days|times?)\b/] },
    { key: 'notice_period', takes: ['text', 'area', 'choice'], long: true,
      match: [/\bnotice period\b/, /\bperiod of notice\b/, /\bhow much notice\b/, /\bnotice (required|do you)\b/] },
    { key: 'salary_expectation', takes: ['text', 'area'], long: true,
      match: [/\b(salary|compensation|remuneration|pay|package|rate)\b.{0,25}\b(expect\w*|requirements?|desired|target|range|seeking|looking for|sought)\b/,
              /\b(expected|desired|target|required|anticipated|minimum)\b.{0,15}\b(salary|compensation|remuneration|pay|package|rate|earnings)\b/, /\bday rate\b/] },
    { key: 'how_heard', takes: ['text', 'choice', 'area'], long: true,
      match: [/\bhow did you (first )?(hear|find|learn|come across|discover|get to know)\b/,
              /\bwhere did you (first )?(hear|see|find|learn|come across)\b/, /\bheard about\b/,
              /\b(referral|application|candidate) source\b/, /^source$/, /\bsource of (your )?application\b/] },
    { key: 'cover_letter', takes: ['area', 'text'],
      match: [/\bcover(ing)? (letter|note)\b/, /\bmotivation(al)? letter\b/, /\bletter of motivation\b/],
      not: [/\b(upload|attach|file)\b/] },

    /* Diversity: only these three, only into a choice, only an exact option. */
    { key: 'gender', takes: ['choice'], diversity: true, long: true, match: [/\bgender\b/] },
    { key: 'ethnicity', takes: ['choice'], diversity: true, long: true,
      match: [/\bethnic(ity)?\b/, /\brace\b/, /\bracial\b/] },
    { key: 'disability', takes: ['choice'], diversity: true, long: true, match: [/\bdisab(ility|ilities|led)\b/],
      not: [/\b(scheme|guaranteed|confident|interview|support|register\w*|benefits?|allowance)\b/] },

    /* Repeating blocks: the Nth block on the page takes the Nth entry of the list. */
    { key: 'employment.employer', takes: ['text'], block: 'employment',
      match: [/\b(employer|company|organi[sz]ation|firm)( name)?\b/],
      not: [/\b(address|city|country|location|phone|email|website|size|type|sector|industry|contact|manager|supervisor|reason|leaving|salary|pay)\b/] },
    { key: 'employment.title', takes: ['text'], block: 'employment',
      match: [/\b(job|position|role) ?title\b/, /^(title|position|role)( held)?$/] },
    { key: 'employment.start', takes: ['text', 'choice'], block: 'employment', date: true,
      match: [/^(start(ed)?( date)?|(date )?from|from date|date (started|joined))$/, /\bstart date\b/] },
    { key: 'employment.end', takes: ['text', 'choice'], block: 'employment', date: true,
      match: [/^(end(ed)?( date)?|(date )?to|to date|until|date (left|ended)|leaving date)$/, /\bend date\b/] },
    { key: 'employment.description', takes: ['area', 'text'], block: 'employment',
      match: [/\b(description|responsibilit\w*|duties|summary|achievements)\b/] }
  ];

  var AUTOCOMPLETE = {
    'given-name': 'first_name', 'family-name': 'last_name', 'name': 'full_name', 'email': 'email',
    'tel': 'phone', 'tel-national': 'phone', 'street-address': 'address_line1', 'address-line1': 'address_line1',
    'address-level2': 'city', 'postal-code': 'postcode', 'country': 'country', 'country-name': 'country'
  };

  /* Education answers may also come as a list (`education: [{university, degree, degree_class, end}]`). */
  var EDUCATION_LIST = { university: 'university', degree: 'degree', degree_class: 'degree_class', graduation_date: 'end' };

  /* ---- 1c. Option texts that mean the same thing (all normalised). */
  var SAME_MEANING = [
    ['united kingdom', 'uk', 'u k', 'great britain', 'gb', 'gbr', 'britain', 'united kingdom uk', 'uk united kingdom',
     'united kingdom gb', 'united kingdom gbr', 'the united kingdom', 'united kingdom of great britain and northern ireland'],
    ['united states', 'usa', 'us', 'u s', 'u s a', 'united states of america', 'america', 'united states us',
     'united states usa', 'the united states', 'us united states'],
    ['prefer not to say', 'i prefer not to say', 'prefer not to answer', 'prefer not to disclose', 'prefer not to state',
     'prefer not to declare', 'i do not wish to answer', 'i don t wish to answer', 'i do not want to answer',
     'i don t want to answer', 'decline to answer', 'decline to state', 'decline to self identify',
     'i decline to self identify', 'do not wish to disclose', 'i do not wish to disclose', 'do not wish to say',
     'rather not say', 'choose not to disclose', 'i do not wish to self identify'],
    ['male', 'man', 'm'],
    ['female', 'woman', 'f'],
    ['linkedin', 'linked in']
  ];
  var YES = ['yes', 'y', 'true'], NO = ['no', 'n', 'false'];
  var LEADING_YES = /^\s*yes\b\s*([,.\-:;(\u2013\u2014]|$|i\b)/i, LEADING_NO = /^\s*no\b\s*([,.\-:;(\u2013\u2014]|$|i\b)/i;
  var DEGREE_CLASSES = [
    function (n) { return /\b(first|1st|class i|class 1)\b/.test(n) && !/\b(second|2nd|2 1|2 2|third|3rd|upper|lower|ii|iii|year|aid)\b/.test(n); },
    function (n) { return /\b(2 1|upper second|ii 1|ii i|2i)\b/.test(n) && !/\b(2 2|lower)\b/.test(n); },
    function (n) { return /\b(2 2|lower second|ii 2|ii ii|2ii)\b/.test(n) && !/\b(2 1|upper)\b/.test(n); },
    function (n) { return /\b(third|3rd|class iii)\b/.test(n) && !/\b(first|second)\b/.test(n); }
  ];
  var NEGATIVE_PHRASING = /\b(not|without|unable|never|unless|cannot|can t|don t|won t|isn t|aren t|no (right|permission|entitlement|need|requirement|longer)|ever (been|had)|refus\w*|denied|declined|reject\w*|restrict\w*|revok\w*|expir\w*|limit\w*|condition\w*|prevent\w*|lack\w*|lost|los[et])\b/;
  var CONFIRM_FIELD = /\b(confirm|re ?enter|retype|repeat|verify|again)\b/;

  /* ---- 1d. Controls that submit or move on. Counted, reported, never activated. */
  var SUBMIT_WORDS = /\b(submit|apply|send|finish|complete|done|register|sign ?(in|up|on)|log ?(in|on)|create (an |my |your |a new )?account|confirm|review|continue|next|proceed|save)\b/;
  var NEXT_WORDS = /^(next|continue|proceed|forward|save (and )?(continue|next|proceed)|(go to |continue to )?(the )?next (step|page|section))\b/;
  var ACCOUNT_WORDS = /\b(sign ?(in|up|on)|log ?(in|on)|create (an |my |your |a new )?account|register|subscribe|search)\b/;
  var SUBMIT_ATTRS = /\b(submit|send application|(btn|button) (next|continue|apply|send)|(next|continue|apply|send) (btn|button))\b/;
  var RISKY_HANDLER = /submit|\.click\s*\(|\bopen\s*\(|navigate|href|location|postback|history\.|fetch\s*\(|xmlhttp|\.post\s*\(|ajax|(next|continue|proceed|send|apply|finish|advance|goto|step)\w*\s*\(/i;

  /* ---- 1e. Block headings ("Education", "Work experience"). */
  var EMPLOYMENT_HEADING = /^(\d+ )?(your |add |previous |relevant |professional |current |most recent )*(work(ing)? |employment |job |career |professional )*(experience|history|employment|employer|position|role|job)s?( history| details| information| \d+)*$/;
  var EDUCATION_HEADING = /^(\d+ )?(your |my |add |highest |higher )*(education|qualifications?|academic (history|background|qualifications?)|degrees?|university|studies)( history| details| information| and qualifications| \d+)*$/;
  var EMPLOYMENT_ATTR = /\b(work ?experiences?|employment ?(history|details)?|work ?history|job ?history|experiences? \d+)\b/;
  var EDUCATION_ATTR = /\b(educations?|qualifications?|academic)\b/;

  var MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
  var GENERIC_LABEL = /^(please )?(select|choose|pick)( one| an? (option|item|value)| from (the )?list)( |$)|^(please )?(select|choose|pick)$/;
  var TEXT_TYPES = { text: 1, email: 1, tel: 1, url: 1, number: 1, date: 1, month: 1 };   /* never type=search */
  var CONTROL_SEL = 'input:not([type="hidden"]),select,textarea,[role="combobox"],[aria-haspopup="listbox"],[contenteditable="true"],[contenteditable=""]';
  var SKIP_TEXT = { SCRIPT: 1, STYLE: 1, SELECT: 1, TEXTAREA: 1, INPUT: 1, OPTION: 1, BUTTON: 1, NOSCRIPT: 1, TEMPLATE: 1, svg: 1, SVG: 1, DATALIST: 1 };
  var MAX_LABEL = 120;

  /* =====================================================================
   * 2. TEXT, DATES, OPTIONS  (no DOM needed - also used from Node)
   * ===================================================================== */

  function norm(s) {
    if (s == null) return '';
    s = String(s);
    if (s.length > 20000) s = s.slice(0, 20000);
    if (s.normalize) s = s.normalize('NFKD');
    return s.replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, ' ').trim();
  }
  /* For name/id/data-* values: firstName -> "first name", line1 -> "line 1". */
  function attrNorm(s) {
    if (s == null) return '';
    return norm(String(s).replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Za-z])(\d)/g, '$1 $2').replace(/(\d)([A-Za-z])/g, '$1 $2'));
  }
  function labelNorm(s) {
    return norm(s).replace(/\b(dd|mm|mmm|mmmm|yy|yyyy)\b/g, ' ').replace(/\s+/g, ' ').trim()
      .replace(/^((required|optional|mandatory) )+/, '').replace(/( (required|optional|mandatory|field))+$/, '').trim();
  }
  /* Plain text for the report: no markup, no control characters, bounded. */
  function clean(s, max) {
    max = max || MAX_LABEL;
    s = String(s == null ? '' : s).slice(0, 2000)
      .replace(/<[^>]{0,200}>/g, ' ').replace(/[<>]/g, ' ')
      .replace(/[\u0000-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, ' ')
      .replace(/\s+/g, ' ').trim();
    var chars = Array.from(s);
    if (chars.length > max) s = chars.slice(0, max - 1).join('').trim() + '\u2026';
    return s;
  }
  function yesNo(v) {
    if (v === true) return 'yes';
    if (v === false) return 'no';
    var n = norm(v);
    if (YES.indexOf(n) >= 0) return 'yes';
    if (NO.indexOf(n) >= 0) return 'no';
    return null;
  }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function monthIndex(word) {
    var w = norm(word);
    for (var i = 0; i < 12; i++) if (w === MONTHS[i] || (w.length >= 3 && w === MONTHS[i].slice(0, 3)) || (w === 'sept' && i === 8)) return i + 1;
    return 0;
  }

  /* Reads "2026-07-02", "2026-07", "2026", "2 July 2026", "July 2026", "July 2, 2026",
   * "07/2026" and unambiguous "31/12/2026". Returns {y, m, d} with m or d possibly missing. */
  function parseDate(v) {
    if (v == null) return null;
    if (typeof v === 'object' && v.y) return v;
    var s = String(v).trim(), m, out = null;
    if ((m = /^(\d{4})-(\d{1,2})(?:-(\d{1,2}))?$/.exec(s))) out = { y: +m[1], m: +m[2], d: m[3] ? +m[3] : null };
    else if ((m = /^(\d{4})$/.exec(s))) out = { y: +m[1], m: null, d: null };
    else if ((m = /^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$/.exec(s)) && monthIndex(m[2])) out = { y: +m[3], m: monthIndex(m[2]), d: +m[1] };
    else if ((m = /^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$/.exec(s)) && monthIndex(m[1])) out = { y: +m[3], m: monthIndex(m[1]), d: +m[2] };
    else if ((m = /^([A-Za-z]{3,9})\.?,?\s+(\d{4})$/.exec(s)) && monthIndex(m[1])) out = { y: +m[2], m: monthIndex(m[1]), d: null };
    else if ((m = /^(\d{1,2})\/(\d{4})$/.exec(s))) out = { y: +m[2], m: +m[1], d: null };
    else if ((m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(s))) {
      var a = +m[1], b = +m[2];
      if (a > 12 && b <= 12) out = { y: +m[3], m: b, d: a };
      else if (b > 12 && a <= 12) out = { y: +m[3], m: a, d: b };
      else if (a === b) out = { y: +m[3], m: a, d: a };
    }
    if (!out) return null;
    if (out.y < 1900 || out.y > 2100) return null;
    if (out.m != null && (out.m < 1 || out.m > 12)) return null;
    if (out.d != null && (out.d < 1 || out.d > 31)) return null;
    return out;
  }

  /* Finds a format such as DD/MM/YYYY, MM/YYYY or YYYY in a hint. Returns tokens or null. */
  function formatFromText(text) {
    if (!text) return null;
    var re = /(?:^|[^a-z])((?:d{1,2}|m{1,4}|y{2,4})(?:\s?[\/\-. ]\s?(?:d{1,2}|m{1,4}|y{2,4})){0,2})(?![a-z])/gi, m;
    text = String(text).slice(0, 400);
    while ((m = re.exec(text))) {
      var tokens = m[1].split(/(\s?[\/\-. ]\s?)/), kinds = {}, ok = true, parts = 0;
      for (var i = 0; i < tokens.length; i += 2) {
        var k = tokens[i].charAt(0).toLowerCase();
        if (kinds[k]) ok = false;
        kinds[k] = tokens[i].length; parts++;
        tokens[i] = tokens[i].toUpperCase();
      }
      if (!ok || !kinds.y) continue;
      if (parts === 1 && kinds.y !== 4) continue;
      return tokens;
    }
    return null;
  }
  function formatFromPattern(p) {
    if (!p) return null;
    p = String(p).replace(/\[0-9\]/g, '\\d').replace(/^\^|\$$/g, '');
    if (p === '\\d{4}-\\d{2}-\\d{2}') return ['YYYY', '-', 'MM', '-', 'DD'];
    if (p === '\\d{2}/\\d{4}' || p === '\\d{2}\\/\\d{4}') return ['MM', '/', 'YYYY'];
    if (p === '\\d{4}-\\d{2}') return ['YYYY', '-', 'MM'];
    if (p === '\\d{4}') return ['YYYY'];
    return null;
  }
  /* "e.g. 31/12/2025" tells us the order when one number is above 12. */
  function formatFromExample(text) {
    var m = /(?:^|\D)(\d{1,2})([\/\-.])(\d{1,2})\2(\d{4})(?!\d)/.exec(String(text || '').slice(0, 400));
    if (!m) return null;
    if (+m[1] > 12 && +m[3] <= 12) return ['DD', m[2], 'MM', m[2], 'YYYY'];
    if (+m[3] > 12 && +m[1] <= 12) return ['MM', m[2], 'DD', m[2], 'YYYY'];
    return null;
  }
  /* Writes a parsed date with the tokens. Returns null when the answer lacks a needed part. */
  function formatDate(date, tokens) {
    var out = '';
    for (var i = 0; i < tokens.length; i++) {
      var t = tokens[i];
      if (i % 2) { out += t; continue; }
      if (t.charAt(0) === 'Y') out += t.length === 2 ? String(date.y).slice(2) : String(date.y);
      else if (t.charAt(0) === 'M') {
        if (date.m == null) return null;
        out += t.length === 1 ? String(date.m) : t.length === 2 ? pad2(date.m)
          : t.length === 3 ? cap(MONTHS[date.m - 1].slice(0, 3)) : cap(MONTHS[date.m - 1]);
      } else {
        if (date.d == null) return null;
        out += t.length === 1 ? String(date.d) : pad2(date.d);
      }
    }
    return out;
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  function datePartWord(n) {
    if (n === 'day' || n === 'dd' || n === 'd') return 'day';
    if (n === 'month' || n === 'mm' || n === 'm' || n === 'mon') return 'month';
    if (n === 'year' || n === 'yyyy' || n === 'yy' || n === 'yr') return 'year';
    return null;
  }
  function datePartFromAttrs(list) {
    /* one part word only: "dob month" is a part, "dd mm yyyy" is a whole-date format */
    for (var i = 0; i < list.length; i++) {
      var found = {}, re = /\b(day|month|year|dd|mm|yyyy)\b/g, m;
      while ((m = re.exec(list[i]))) found[datePartWord(m[1])] = true;
      var kinds = Object.keys(found);
      if (kinds.length === 1) return kinds[0];
      if (kinds.length > 1) return null;
    }
    return null;
  }
  /* What a list of options holds: days, months or years (or nothing obvious). */
  function optionsShape(opts) {
    if (opts.length < 3) return null;
    var allYears = true, allNum = true, months = 0, max = 0;
    opts.forEach(function (o) {
      if (!/^\d{4}$/.test(o.n)) allYears = false;
      if (/^\d{1,2}$/.test(o.n)) max = Math.max(max, +o.n); else allNum = false;
      if (monthIndex(o.n) || monthIndex(o.n.replace(/^\d{1,2} /, '')) || monthIndex(o.n.replace(/ \d{1,2}$/, ''))) months++;
    });
    if (allYears) return 'year';
    if (opts.length === 12 && (months === 12 || (allNum && max === 12))) return 'month';
    if (allNum && opts.length >= 28 && opts.length <= 31 && max === opts.length) return 'day';
    return null;
  }
  function datePartTest(date, part) {
    if (part === 'year') return function (o) { return o.n === String(date.y); };
    if (part === 'day') {
      if (date.d == null) return null;
      return function (o) { return o.n === String(date.d) || o.n === pad2(date.d) || o.n.replace(/(st|nd|rd|th)$/, '') === String(date.d); };
    }
    if (date.m == null) return null;
    var name = MONTHS[date.m - 1], abbr = name.slice(0, 3), nums = [String(date.m), pad2(date.m)];
    return function (o) {
      var n = o.n;
      if (n === name || n === abbr || nums.indexOf(n) >= 0) return true;
      var m = /^(\d{1,2}) ([a-z]+)$/.exec(n) || /^([a-z]+) (\d{1,2})$/.exec(n);
      if (!m) return false;
      var num = /^\d/.test(m[1]) ? m[1] : m[2], word = /^\d/.test(m[1]) ? m[2] : m[1];
      return +num === date.m && (word === name || word === abbr);
    };
  }

  /* An answer entry may be a RegExp or a string written as /source/flags. */
  function asRegex(entry) {
    if (entry instanceof RegExp) return entry;
    if (typeof entry !== 'string') return null;
    var m = /^\/(.+)\/([a-z]*)$/.exec(entry);
    if (!m) return null;
    try { return new RegExp(m[1], m[2].replace(/[^imsu]/g, '') || 'i'); } catch (e) { return null; }
  }

  /* The ordered tests an option must pass to count as "the answer". Never a nearest match. */
  function optionTests(entry) {
    var re = asRegex(entry);
    if (re) return [function (o) { re.lastIndex = 0; return re.test(o.text); }];
    var s = norm(entry === true ? 'yes' : entry === false ? 'no' : entry), tests = [];
    if (!s) return tests;
    tests.push(function (o) { return o.n === s; });
    var yn = yesNo(entry);
    if (yn) tests.push(function (o) { return (yn === 'yes' ? YES : NO).indexOf(o.n) >= 0; });
    var same = null;
    SAME_MEANING.forEach(function (g) { if (g.indexOf(s) >= 0) same = g; });
    if (same) tests.push(function (o) { return same.indexOf(o.n) >= 0; });
    DEGREE_CLASSES.forEach(function (isClass) { if (isClass(s)) tests.push(function (o) { return isClass(o.n); }); });
    if (yn) tests.push(function (o) { return (yn === 'yes' ? LEADING_YES : LEADING_NO).test(o.text); });
    if (s.length > 1) tests.push(function (o) { return o.v === s; });
    if (same) tests.push(function (o) { return same.indexOf(o.v) >= 0; });
    return tests;
  }

  /* opts: [{text, value}]. Returns {pick}, {many:[...]} or {none:true, why}. */
  function findOption(opts, answer, date, part) {
    opts.forEach(function (o) { if (o.n == null) { o.n = norm(o.text); o.v = norm(o.value); } });
    var lists = [];
    if (date) {
      var parsed = parseDate(answer);
      if (parsed) {
        part = part || optionsShape(opts);
        if (part) {
          var t = datePartTest(parsed, part);
          if (!t) return { none: true, why: 'your answer has no ' + part };
          lists.push([t]);
        } else {
          var cands = [String(parsed.y)];
          if (parsed.m != null) {
            var mn = MONTHS[parsed.m - 1];
            cands = [mn + ' ' + parsed.y, mn.slice(0, 3) + ' ' + parsed.y, pad2(parsed.m) + ' ' + parsed.y,
                     parsed.m + ' ' + parsed.y, parsed.y + ' ' + pad2(parsed.m), String(parsed.y)];
          }
          lists.push(cands.map(function (c) { return function (o) { return o.n === c; }; }));
        }
      }
    }
    if (!lists.length) (Array.isArray(answer) ? answer : [answer]).forEach(function (e) { lists.push(optionTests(e)); });
    for (var i = 0; i < lists.length; i++) {
      for (var j = 0; j < lists[i].length; j++) {
        var hits = opts.filter(lists[i][j]);
        if (hits.length === 1) return { pick: hits[0] };
        if (hits.length > 1) return { many: hits };
      }
    }
    return { none: true };
  }

  function listOptions(opts) {
    var shown = opts.slice(0, 10).map(function (o) { return clean(o.text, 40); }).filter(Boolean);
    return shown.join(' | ') + (opts.length > 10 ? ' | (+' + (opts.length - 10) + ' more)' : '');
  }

  /* Which refusal (if any) applies to these normalised texts. */
  function refusalForTexts(texts, attrTexts, heading) {
    var i, j, k, r;
    for (i = 0; i < REFUSALS.length; i++) {
      r = REFUSALS[i];
      for (j = 0; j < r.match.length; j++) {
        for (k = 0; k < texts.length; k++) if (texts[k] && r.match[j].test(texts[k])) return r;
        for (k = 0; k < attrTexts.length; k++) if (attrTexts[k] && r.match[j].test(attrTexts[k])) return r;
      }
      if (r.attr) for (j = 0; j < r.attr.length; j++) for (k = 0; k < attrTexts.length; k++) if (attrTexts[k] && r.attr[j].test(attrTexts[k])) return r;
    }
    if (heading) for (i = 0; i < REFUSALS.length; i++) {
      r = REFUSALS[i];
      if (r.heading) for (j = 0; j < r.heading.length; j++) if (r.heading[j].test(heading)) return r;
    }
    return null;
  }

  /* Which table rows a piece of label text matches. `section` is '', 'education', 'employment' or 'mixed'. */
  function fieldsForText(text, section, isAttr) {
    var n = isAttr ? text : labelNorm(text), hits = [];
    if (n.length < 2) return hits;
    FIELDS.forEach(function (f) {
      if (n.length > (f.long ? 400 : 80)) return;
      if (f.block && f.block !== section) return;
      if ((f.mine || f.outside_blocks) && section) return;
      if (f.mine && (SOMEONE_ELSE.test(n) || QUESTION_START.test(n))) return;
      var pats = f.match;
      if (f.only_in && f.only_in[section]) pats = pats.concat(f.only_in[section]);
      if (!pats.some(function (re) { return re.test(n); })) return;
      if (f.not && f.not.some(function (re) { return re.test(n); })) return;
      hits.push(f);
    });
    return hits;
  }

  /* Which country a right-to-work or sponsorship question is about. */
  function countryOf(raw) {
    raw = String(raw || '');
    var uk = /\b(UK|U\.K\.|United Kingdom|Great Britain|Britain)\b/i.test(raw);
    var us = /\b(US|USA|U\.S\.A?\.?)(?![A-Za-z])/.test(raw) || /\b(United States|America|H-?1B|green card)\b/i.test(raw);
    var other = /\b(EU|EEA|Europe\w*|Ireland|Germany|France|Canada|Australia|Singapore|Hong Kong|UAE|Dubai|Netherlands|Switzerland|Luxembourg|Spain|Italy|India|Japan|China)\b/i.test(raw);
    if (other || (uk && us)) return 'other';
    return uk ? 'uk' : us ? 'us' : '';
  }

  /* =====================================================================
   * 3. FINDING FIELDS AND THEIR LABELS  (DOM from here on)
   * ===================================================================== */

  function parentOf(node) {
    var p = node.parentNode;
    if (p && p.nodeType === 11 && p.host) return p.host;
    return p && p.nodeType === 1 ? p : null;
  }
  function winOf(el) { return el.ownerDocument.defaultView; }
  function attr(el, name) { return el.getAttribute(name) || ''; }
  function roleOf(el) { return attr(el, 'role').toLowerCase(); }

  function textOf(node, max) {
    var out = [], len = 0;
    max = max || 3000;
    (function walk(n) {
      for (var ch = n.firstChild; ch && len <= max; ch = ch.nextSibling) {
        if (ch.nodeType === 3) { out.push(ch.nodeValue); len += ch.nodeValue.length; }
        else if (ch.nodeType === 1) {
          if (SKIP_TEXT[ch.tagName]) continue;
          if (attr(ch, 'aria-hidden') === 'true') continue;
          var role = roleOf(ch);
          if (role === 'listbox' || role === 'option' || role === 'combobox') continue;
          walk(ch);
        }
      }
    })(node);
    return out.join(' ').replace(/\s+/g, ' ').trim();
  }

  function newSession(root, answers, options) {
    return {
      root: root, answers: answers, options: options,
      hide: new Map(), shown: new Map(), heading: new Map(), sectionOf: new Map(), labelFor: new Map(),
      ids: new WeakMap(), nextId: 1, seen: {}, deferred: [], checks: [], clicks: 0,
      report: { filled: [], left_for_you: [], unsure: [], failed: [], already_filled: [], attach: [],
                unanswered: [], left_blank: [], more_steps: false, submit_controls_seen: 0 }
    };
  }
  function uid(S, obj) {
    if (!obj) return 0;
    var id = S.ids.get(obj);
    if (!id) { id = S.nextId++; S.ids.set(obj, id); }
    return id;
  }

  /* ---- visibility: hidden, off-screen and trap fields are never filled ---- */
  function hidesItself(node) {
    if (node.hidden || attr(node, 'aria-hidden') === 'true' || node.hasAttribute('inert')) return true;
    if (node.tagName === 'DETAILS' && !node.open) return true;
    var cs = winOf(node).getComputedStyle(node);
    if (cs.display === 'none' || parseFloat(cs.opacity) === 0) return true;
    if (/^rect\((0|1)px,? (0|1)px,? (0|1)px,? (0|1)px\)$/.test(cs.clip) || /inset\((50|100)%|circle\(0/.test(cs.clipPath)) return true;
    if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
      var tag = node.tagName;
      if (tag !== 'INPUT' && tag !== 'SELECT' && tag !== 'TEXTAREA') {
        var r = node.getBoundingClientRect();
        if (r.width <= 1 || r.height <= 1) return true;
      }
    }
    return false;
  }
  function hiddenByTree(node, S) {
    if (!node) return false;
    if (S.hide.has(node)) return S.hide.get(node);
    var chain = [], cur = node, result = false;
    while (cur) {
      if (S.hide.has(cur)) { result = S.hide.get(cur); break; }
      chain.push(cur);
      if (hidesItself(cur)) { result = true; break; }
      var p = parentOf(cur);
      if (!p) {
        var frame = null;
        try { frame = winOf(cur).frameElement; } catch (e) { frame = null; }
        if (frame && frame.ownerDocument !== cur.ownerDocument) { result = !isShown(frame, S); }
        break;
      }
      cur = p;
    }
    chain.forEach(function (n) { S.hide.set(n, result); });
    /* a hidden ancestor hides everything below, but a visible leaf says nothing about its parents' other children */
    return result;
  }
  function isShown(el, S) {
    if (S.shown.has(el)) return S.shown.get(el);
    var ok = true, win = winOf(el);
    if (hiddenByTree(el, S)) ok = false;
    else if (!el.getClientRects().length) ok = false;
    else if (typeof el.checkVisibility === 'function' && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) ok = false;
    else {
      var cs = win.getComputedStyle(el), r = el.getBoundingClientRect();
      if (cs.visibility !== 'visible') ok = false;
      else if (r.width <= 1 || r.height <= 1) ok = false;
      else if (cs.position === 'fixed' ? (r.right <= 0 || r.bottom <= 0) : (r.right + win.scrollX <= 0 || r.bottom + win.scrollY <= 0)) ok = false;
      else if (r.left + win.scrollX > 20000) ok = false;
    }
    S.shown.set(el, ok);
    return ok;
  }
  /* Styled tick-boxes often hide the real input and draw their own; then the label must be visible. */
  function isTickShown(el, S) {
    if (isShown(el, S)) return true;
    if (el.hidden || attr(el, 'aria-hidden') === 'true') return false;
    var p = parentOf(el);
    if (!p || hiddenByTree(p, S)) return false;
    var labs = el.labels || [];
    for (var i = 0; i < labs.length; i++) if (isShown(labs[i], S)) return true;
    return false;
  }

  /* ---- labels ---- */
  function labelsByFor(el, S) {
    var rootNode = el.getRootNode(), map = S.labelFor.get(rootNode);
    if (!map) {
      map = {};
      var all = rootNode.querySelectorAll('label[for]');
      for (var i = 0; i < all.length; i++) { var f = attr(all[i], 'for'); (map['$' + f] = map['$' + f] || []).push(all[i]); }
      S.labelFor.set(rootNode, map);
    }
    return el.id ? (map['$' + el.id] || []) : [];
  }
  function ownLabel(el, S) {
    var parts = [], labs = el.labels, i;
    if (labs && labs.length) for (i = 0; i < labs.length; i++) parts.push(textOf(labs[i]));
    else if (!('labels' in el)) {
      var wrap = el.closest('label');
      if (wrap) parts.push(textOf(wrap));
      labelsByFor(el, S).forEach(function (l) { parts.push(textOf(l)); });
    }
    return parts.filter(Boolean).join(' ');
  }
  function ariaLabel(el) {
    var parts = [attr(el, 'aria-label')], ids = attr(el, 'aria-labelledby').split(/\s+/), rootNode = el.getRootNode();
    ids.forEach(function (id) {
      if (!id || !rootNode.getElementById) return;
      var t = rootNode.getElementById(id);
      if (t && t !== el) parts.push(textOf(t));
    });
    return parts.filter(Boolean).join(' ').trim();
  }
  function describedBy(el) {
    var out = [], rootNode = el.getRootNode();
    attr(el, 'aria-describedby').split(/\s+/).forEach(function (id) {
      var t = id && rootNode.getElementById ? rootNode.getElementById(id) : null;
      if (t) out.push(textOf(t, 400));
    });
    return out.join(' ');
  }
  /* The words after a bare radio or tick-box:  <input type=checkbox> I agree  */
  function textAfter(el) {
    for (var n = el.nextSibling; n; n = n.nextSibling) {
      if (n.nodeType === 3) { if (n.nodeValue.trim()) return n.nodeValue.trim(); continue; }
      if (n.nodeType !== 1) continue;
      if (n.tagName === 'BR') break;
      if (n.matches(CONTROL_SEL) || n.querySelector(CONTROL_SEL)) break;
      var t = textOf(n);
      if (t) return t;
    }
    return '';
  }
  /* Help text that belongs to one field: aria-describedby, and whatever follows the
   * control inside its own row. */
  function helpText(members) {
    var el = members[members.length - 1], out = [describedBy(members[0]), attr(members[0], 'aria-description')], node = el;
    function mine(c) { return members.indexOf(c) >= 0; }
    for (var level = 0; level < 4 && node; level++) {
      var p = parentOf(node);
      if (!p || node.parentNode !== p) break;
      var row = !/^(FORM|BODY|HTML|FIELDSET|TABLE|TBODY)$/.test(p.tagName) && controlsIn(p).every(mine) &&
        !p.querySelector('button,input[type="submit"],input[type="button"],input[type="image"],[role="button"]');
      for (var sib = node.nextSibling; sib; sib = sib.nextSibling) {
        if (sib.nodeType === 3) { out.push(sib.nodeValue); continue; }
        if (sib.nodeType !== 1) continue;
        if (sib.matches(CONTROL_SEL) || sib.querySelector(CONTROL_SEL)) return out.join(' ').slice(0, 2000);
        if (!row && !/^(SMALL|SPAN|EM|I|B|STRONG|ABBR|SUP|SUB)$/.test(sib.tagName) &&
            !/\b(help|hint|desc|description|note|info|caption|instructions?)\b/.test(attrNorm(attr(sib, 'class') + ' ' + attr(sib, 'id')))) break;
        out.push(textOf(sib, 600));
      }
      if (!row) break;
      node = p;
    }
    return out.join(' ').slice(0, 2000);
  }
  /* The plain text between the previous field and this one (its own label aside). */
  function textBefore(members) {
    var out = [], size = 0, node = members[0];
    function mine(c) { return members.indexOf(c) >= 0; }
    for (var level = 0; level < 6 && node; level++) {
      for (var sib = node.previousSibling; sib; sib = sib.previousSibling) {
        var t = '';
        if (sib.nodeType === 3) t = sib.nodeValue.trim();
        else if (sib.nodeType === 1) {
          if (sib.tagName === 'SCRIPT' || sib.tagName === 'STYLE') continue;
          if (sib.matches(CONTROL_SEL)) { if (mine(sib)) continue; return out.join(' '); }
          var inside = controlsIn(sib);
          if (inside.length) { if (inside.every(mine)) continue; return out.join(' '); }
          if (sib.tagName === 'LABEL' && sib.control) { if (mine(sib.control)) continue; return out.join(' '); }
          t = textOf(sib, 2000);
        }
        if (t) { out.push(t); size += t.length; if (out.length >= 4 || size > 3000) return out.join(' '); }
      }
      var p = parentOf(node);
      if (!p || node.parentNode !== p || /^(FORM|BODY|HTML)$/.test(p.tagName) || !controlsIn(p).every(mine)) break;
      node = p;
    }
    return out.join(' ');
  }
  function tickLabel(el, S) { return ownLabel(el, S) || ariaLabel(el) || textAfter(el); }

  function controlsIn(el) { return Array.prototype.slice.call(el.querySelectorAll(CONTROL_SEL)); }

  /* Text sitting just before a control (or group) that belongs to it alone:
   * a preceding sibling, the table cell to the left, a caption above its wrapper. */
  function nearbyText(members) {
    var node = members[0];
    function mine(c) { return members.indexOf(c) >= 0; }
    for (var level = 0; level < 6 && node; level++) {
      for (var sib = node.previousSibling; sib; sib = sib.previousSibling) {
        if (sib.nodeType === 3) { var t = sib.nodeValue.replace(/\s+/g, ' ').trim(); if (t) return t.slice(0, 600); continue; }
        if (sib.nodeType !== 1) continue;
        var tag = sib.tagName;
        if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'BR' || tag === 'HR') continue;
        if (sib.matches(CONTROL_SEL)) { if (mine(sib)) continue; return ''; }
        if (tag === 'LABEL' && sib.control) { if (mine(sib.control)) continue; return ''; }
        var inside = controlsIn(sib);
        if (inside.length) { if (inside.every(mine)) continue; return ''; }
        var txt = textOf(sib, 700);
        if (txt) return txt.length > 600 ? '' : txt;
      }
      var p = parentOf(node);
      if (!p || p.tagName === 'FORM' || p.tagName === 'BODY' || p.tagName === 'HTML') break;
      if (!controlsIn(p).every(mine)) break;
      node = p;
    }
    return '';
  }

  /* In a grid of inputs, the heading of the column the input sits in. */
  function columnHeader(el) {
    var cell = el.closest('td,th'), table = el.closest('table');
    if (!cell || !table || controlsIn(cell).length !== 1) return '';
    var row = cell.parentElement, head = null;
    if (table.tHead && table.tHead.rows.length) head = table.tHead.rows[table.tHead.rows.length - 1];
    for (var r = row.previousElementSibling; r && !head; r = r.previousElementSibling) {
      if (!r.cells || r.cells.length !== row.cells.length) break;
      if (!r.querySelector(CONTROL_SEL) && Array.prototype.every.call(r.cells, function (x) { return x.tagName === 'TH'; })) head = r;
    }
    if (!head || head.cells.length !== row.cells.length) return '';
    return textOf(head.cells[cell.cellIndex], 300);
  }

  function legendOf(fieldset) {
    for (var ch = fieldset.firstElementChild; ch; ch = ch.nextElementSibling) if (ch.tagName === 'LEGEND') return textOf(ch, 600);
    return '';
  }
  function legendsAbove(el) {
    var out = [];
    for (var p = parentOf(el); p; p = parentOf(p)) {
      if (p.tagName === 'FIELDSET') { var t = legendOf(p); if (t) out.push(t); }
      else { var role = roleOf(p); if (role === 'group' || role === 'radiogroup') { var a = ariaLabel(p); if (a) out.push(a); } }
    }
    return out;
  }
  /* The question a radio or tick-box group answers. */
  function groupQuestion(members) {
    var first = members[0];
    function mine(c) { return members.indexOf(c) >= 0; }
    var fs = first.closest('fieldset');
    if (fs && members.every(function (m) { return fs.contains(m); }) && controlsIn(fs).every(mine)) {
      var lg = legendOf(fs);
      if (lg) return lg;
    }
    var rg = first.closest('[role="radiogroup"],[role="group"]');
    if (rg && members.every(function (m) { return rg.contains(m); }) && controlsIn(rg).every(mine)) {
      var a = ariaLabel(rg);
      if (a) return a;
    }
    return nearbyText(members);
  }

  /* ---- section headings ---- */
  function isSoftHeading(n) {
    if (/^(sign ?(in|up|on)|log ?(in|on)|create (an |your |my |a new )?account|register|returning (candidate|applicant|user)s?)( here| now| below)?$/.test(n)) return true;
    return REFUSALS.some(function (r) { return r.soft && r.heading.some(function (re) { return re.test(n); }); });
  }
  /* "Passport number" sitting right above its own box is that box's label, not the
   * heading of everything that follows. */
  function actsAsLabel(el) {
    if (el.tagName === 'LABEL') return true;
    var next = el.nextElementSibling;
    if (!next) return false;
    var ctl = next.matches(CONTROL_SEL) ? [next] : controlsIn(next);
    if (!ctl.length) return false;
    if (ctl.every(function (c) { return c.tagName === 'INPUT' && (c.type === 'radio' || c.type === 'checkbox'); })) return true;
    return ctl.length === 1 && !(ctl[0].labels && ctl[0].labels.length) && !attr(ctl[0], 'aria-label') && !attr(ctl[0], 'aria-labelledby');
  }
  function headingText(el) {
    var tag = el.tagName;
    if (/^H[1-6]$/.test(tag) || tag === 'LEGEND' || tag === 'CAPTION' || roleOf(el) === 'heading') return textOf(el, 300);
    if (el.matches(CONTROL_SEL) || el.querySelector(CONTROL_SEL)) return '';
    if (tag === 'SCRIPT' || tag === 'STYLE') return '';
    var plain = textOf(el, 400);
    if (plain && plain.length <= 60 && /\b(heading|title|section header|subtitle)\b/.test(attrNorm(attr(el, 'class')))) return plain;
    if (plain && !actsAsLabel(el) && ((plain.length <= 60 && isSoftHeading(norm(plain))) || (plain.length <= 300 && LEAD_IN.test(norm(plain))))) return plain;
    if (tag === 'TR') {
      var cells = el.children;
      return cells.length === 1 ? textOf(el, 300) : '';
    }
    if (tag === 'P' || tag === 'DIV' || tag === 'TD' || tag === 'TH') {
      var only = el.children.length === 1 ? el.children[0] : null;
      if (only && /^(B|STRONG|U)$/.test(only.tagName)) {
        var t = textOf(el, 300);
        if (t && t.length <= 80 && t === textOf(only, 300)) return t;
      }
    }
    return '';
  }
  /* The nearest heading above a node, skipping earlier blocks that have their own heading. */
  function headingAbove(el, S) {
    var chain = [], node = el, result = '';
    while (node) {
      if (S.heading.has(node)) { result = S.heading.get(node); break; }
      chain.push(node);
      var prev = node.previousElementSibling;
      if (!prev) { node = parentOf(node); continue; }
      var h = headingText(prev);
      if (h) { result = h; break; }
      if (!prev.querySelector(CONTROL_SEL)) {
        var inner = prev.querySelectorAll('h1,h2,h3,h4,h5,h6,legend,[role="heading"]');
        if (inner.length) { result = textOf(inner[inner.length - 1], 300); break; }
      }
      node = prev;
    }
    chain.forEach(function (n) { S.heading.set(n, result); });
    return result;
  }

  function attrStrings(el) {
    var out = [];
    ['name', 'id'].forEach(function (a) { var v = attr(el, a); if (v && v.length <= 120) out.push(attrNorm(v)); });
    for (var i = 0; i < el.attributes.length; i++) {
      var at = el.attributes[i];
      if (!/^data-/.test(at.name) || !at.value || at.value.length > 80) continue;
      if (/^[\[{]|:\/\/|^[0-9a-f\-]{6,}$/i.test(at.value)) continue;
      out.push(attrNorm(at.value));
    }
    return out.filter(Boolean);
  }

  /* id / class / data-* of the boxes around a field ("referee-2", "login-form"). */
  function boxNames(el, S) {
    var out = [], node = parentOf(el);
    for (var depth = 0; node && depth < 10; depth++, node = parentOf(node)) {
      ['id', 'class', 'name', 'data-automation-id', 'data-testid', 'data-section', 'data-qa', 'aria-label'].forEach(function (a) {
        var v = attr(node, a);
        if (v && v.length <= 200) out.push(attrNorm(v));
      });
    }
    return out;
  }

  /* Is the field inside an Education or an Employment block? Nearest sign wins. */
  function blockSign(texts, isAttr) {
    var emp = false, edu = false;
    texts.forEach(function (t) {
      if (!t) return;
      if ((isAttr ? EMPLOYMENT_ATTR : EMPLOYMENT_HEADING).test(t)) emp = true;
      if ((isAttr ? EDUCATION_ATTR : EDUCATION_HEADING).test(t)) edu = true;
    });
    return emp && edu ? 'mixed' : emp ? 'employment' : edu ? 'education' : '';
  }
  function blockOfContainer(node, S) {
    var chain = [], result = '';
    while (node) {
      if (S.sectionOf.has(node)) { result = S.sectionOf.get(node); break; }
      chain.push(node);
      var sign = '';
      if (node.tagName === 'FIELDSET') sign = blockSign([labelNorm(legendOf(node))], false);
      if (!sign) {
        var vals = [];
        ['id', 'data-automation-id', 'data-testid', 'data-section', 'data-qa'].forEach(function (a) { var v = attr(node, a); if (v && v.length <= 80) vals.push(attrNorm(v)); });
        sign = blockSign(vals, true);
      }
      if (sign) { result = sign; break; }
      node = parentOf(node);
    }
    chain.forEach(function (n) { S.sectionOf.set(n, result); });
    return result;
  }
  function blockOf(el, attrs, heading, S) {
    return blockSign(attrs, true) || blockOfContainer(parentOf(el), S) || blockSign([labelNorm(heading)], false);
  }

  /* ---- walking the page, through open shadow roots and same-origin frames ---- */
  function collect(root) {
    var out = { controls: [], actions: [], blockedFrames: [] };
    (function walk(scopeNode) {
      var els = scopeNode.querySelectorAll('*');
      for (var i = 0; i < els.length; i++) {
        var el = els[i], tag = el.tagName, role = roleOf(el);
        if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || role === 'combobox' || role === 'checkbox' ||
            role === 'radio' || role === 'switch' || role === 'textbox' || attr(el, 'aria-haspopup') === 'listbox' ||
            el.isContentEditable) out.controls.push(el);
        if (tag === 'BUTTON' || tag === 'A' || tag === 'INPUT' || role === 'button' || role === 'link' || el.hasAttribute('onclick')) out.actions.push(el);
        if (el.shadowRoot) walk(el.shadowRoot);
        if (tag === 'IFRAME' || tag === 'FRAME') {
          var doc = null;
          try { doc = el.contentDocument; } catch (e) { doc = null; }
          if (doc && doc.documentElement) walk(doc); else out.blockedFrames.push(el);
        }
      }
    })(root);
    return out;
  }

  function kindOf(el) {
    var tag = el.tagName, role = roleOf(el);
    if (tag === 'SELECT') return 'select';
    if (tag === 'TEXTAREA') return 'area';
    if (tag === 'INPUT') {
      var t = el.type;
      if (t === 'password') return 'password';
      if (t === 'file') return 'file';
      if (t === 'radio') return 'radio';
      if (t === 'checkbox') return 'checkbox';
      /* <input type=button aria-haspopup=listbox>: a styled dropdown (Revolut and others). */
      if (t === 'button' && (role === 'combobox' || attr(el, 'aria-haspopup') === 'listbox')) return 'dropdown';
      if (!TEXT_TYPES[t]) return null;
      if (role === 'combobox' || el.hasAttribute('list') || el.hasAttribute('aria-autocomplete')) return 'typeahead';
      return 'text';
    }
    if (role === 'combobox' || attr(el, 'aria-haspopup') === 'listbox') {
      if (el.querySelector('[role="combobox"],[aria-haspopup="listbox"]')) return null; /* the inner one is the control */
      return 'dropdown';
    }
    if (role === 'checkbox' || role === 'radio' || role === 'switch') return 'customtick';
    if (role === 'textbox' || el.isContentEditable) {
      var p = parentOf(el);
      if (p && p.isContentEditable) return null;
      return 'rich';
    }
    return null;
  }

  function buildUnits(controls, S) {
    var units = [], groups = {};
    controls.forEach(function (el) {
      var kind = kindOf(el);
      if (!kind) return;
      if (kind === 'file') {
        var holder = parentOf(el);
        if (holder && !hiddenByTree(holder, S)) units.push({ kind: 'file', el: el, members: [el] });
        return;
      }
      if (el.disabled || attr(el, 'aria-disabled') === 'true' || (el.matches && el.matches(':disabled'))) return;
      if (el.closest('[role="search"],search')) return;
      if (kind === 'radio' || kind === 'checkbox') {
        if (!isTickShown(el, S)) return;
        var gk = null, box = el.closest('fieldset,[role="group"],[role="radiogroup"]');
        if (kind === 'checkbox' && box && controlsIn(box).length > 1 &&
            controlsIn(box).every(function (c) { return c.tagName === 'INPUT' && c.type === 'checkbox'; })) gk = 'box' + uid(S, box);
        else if (el.name) gk = kind + uid(S, el.getRootNode()) + '/' + uid(S, el.form) + '/' + el.name;
        else if (kind === 'radio' && box) gk = 'rbox' + uid(S, box);
        if (!gk) { units.push({ kind: 'tick', el: el, members: [el] }); return; }
        if (!groups[gk]) { groups[gk] = { kind: kind === 'radio' ? 'radio' : 'checkgroup', el: el, members: [] }; units.push(groups[gk]); }
        groups[gk].members.push(el);
        return;
      }
      if (!isShown(el, S)) return;
      units.push({ kind: kind, el: el, members: [el] });
    });
    units.forEach(function (u) { if (u.kind === 'checkgroup' && u.members.length === 1) u.kind = 'tick'; });
    return units;
  }

  function realOptions(select) {
    return Array.prototype.filter.call(select.options, function (o) { return !o.disabled && !isPlaceholderOption(o); })
      .map(function (o) { return { el: o, text: o.text, value: o.value, index: o.index, n: norm(o.text), v: norm(o.value) }; });
  }
  function selectShape(el) { return el.tagName === 'SELECT' ? optionsShape(realOptions(el)) : null; }

  /* Day / month / year boxes that together make one date. */
  function isDatePartControl(el, S) {
    if (el.tagName !== 'SELECT' && !(el.tagName === 'INPUT' && TEXT_TYPES[el.type])) return false;
    return !!(datePartWord(norm(ownLabel(el, S))) || datePartWord(norm(ariaLabel(el))) ||
              datePartWord(norm(attr(el, 'placeholder'))) || datePartFromAttrs(attrStrings(el)) || selectShape(el));
  }
  function datePartMates(el, S) {
    var best = [el], node = el;
    for (var i = 0; i < 4; i++) {
      var p = parentOf(node);
      if (!p) break;
      var ctrls = controlsIn(p);
      if (ctrls.length > 3 || !ctrls.every(function (c) { return isDatePartControl(c, S); })) break;
      best = ctrls; node = p;
    }
    return best;
  }

  /* Everything known about one field, gathered once. */
  function describe(u, S) {
    var el = u.el, c = {}, grouped = u.kind === 'radio' || u.kind === 'checkgroup';
    c.label = grouped ? '' : (u.kind === 'tick' ? (ownLabel(el, S) || textAfter(el)) : ownLabel(el, S));
    c.aria = grouped ? '' : ariaLabel(el);
    c.aria = c.aria.slice(0, 3000);
    /* A dropdown "labelled" only by its placeholder ("Select one") has no real label:
     * the question sits in the text above it. */
    if (GENERIC_LABEL.test(norm(c.label)) && norm(c.label).length < 60) c.label = '';
    if (GENERIC_LABEL.test(norm(c.aria)) && norm(c.aria).length < 60) c.aria = '';
    c.placeholder = grouped ? '' : attr(el, 'placeholder').slice(0, 3000);
    c.title = attr(el, 'title').slice(0, 3000);
    c.attrs = attrStrings(el);
    c.autocomplete = norm(attr(el, 'autocomplete'));
    c.group = grouped ? groupQuestion(u.members) : '';
    c.near = !grouped && !c.label && !c.aria ? (nearbyText([el]) || columnHeader(el)) : '';
    c.legends = legendsAbove(el);
    c.heading = headingAbove(el, S);
    c.boxes = boxNames(el, S);
    c.help = u.kind === 'file' ? '' : helpText(grouped ? u.members : [el]);
    c.before = u.kind === 'file' ? '' : textBefore(grouped ? u.members : [el]);
    /* Placeholder-only dropdown: the question is the text before it, minus the placeholder. */
    if (!grouped && !c.label && !c.aria && (!c.near || GENERIC_LABEL.test(norm(c.near))) && c.before) {
      c.near = c.before.replace(/^\s*(please )?(select|choose|pick)( one| an? (option|item|value))?\s*/i, '').trim().slice(0, 400);
    }
    c.human = grouped ? [c.group] : [c.label, c.aria];
    if (u.kind === 'text' || u.kind === 'select') {
      var word = datePartWord(norm(c.label)) || datePartWord(norm(c.aria)) ||
        (!c.label && !c.aria ? (datePartWord(norm(c.placeholder)) || datePartFromAttrs(c.attrs) || selectShape(el)) : null);
      if (word) {
        var mates = datePartMates(el, S), fs = el.closest('fieldset');
        c.group = (fs && controlsIn(fs).every(function (x) { return mates.indexOf(x) >= 0; }) && legendOf(fs)) || nearbyText(mates);
        if (!c.group) mates.some(function (m) { var t = ownLabel(m, S); if (t && !datePartWord(norm(t))) c.group = t; return !!c.group; });
        c.human = [c.group];
        c.near = '';
        u.part = word;
      }
    }
    if (u.kind === 'checkgroup' || u.kind === 'radio') c.optionLabels = u.members.map(function (m) { return tickLabel(m, S); });
    c.block = blockOf(el, c.attrs, c.heading, S);
    var shown = c.human.filter(Boolean)[0] || (u.kind === 'file' && c.heading) || c.near || c.placeholder || c.title || attr(el, 'name') || attr(el, 'id') || '(unlabelled field)';
    u.label = clean(u.part ? (c.group || attr(el, 'name') || 'date') + ' - ' + u.part : String(shown).replace(/[\s*\u2731\u2217]+$/, ''));
    return c;
  }

  /* =====================================================================
   * 4. DECIDING WHAT A FIELD MEANS
   * ===================================================================== */

  function refusalFor(u, c) {
    var texts = [c.label, c.aria, c.placeholder, c.title, c.group, c.near].concat(c.legends).map(norm);
    var attrTexts = c.attrs.concat([c.autocomplete]);
    if (u.kind === 'checkgroup' || u.kind === 'radio') {
      var decl = REFUSALS.filter(function (r) { return r.id === 'declaration'; })[0];
      for (var i = 0; i < c.optionLabels.length; i++) {
        var n = norm(c.optionLabels[i]);
        if (decl.match.some(function (re) { return re.test(n); })) return decl;
      }
    }
    var r = refusalForTexts(texts, attrTexts, norm(c.heading));
    for (var b = 0; b < c.boxes.length && !r; b++) r = refusalForTexts([], [], c.boxes[b]);
    if (!r) {
      var help = norm(c.help), before = norm(c.before);
      if (SIGNING.test(help) || AGREEING.test(help) || SIGNING.test(before)) r = REFUSALS.filter(function (x) { return x.id === 'declaration'; })[0];
    }
    return r;
  }

  /* Forms (or small clusters of fields) that hold a password box, or whose button says
   * "Sign in" / "Create account" / "Subscribe", are not part of the application. */
  function accountFields(scan, S) {
    var set = new Set();
    function addAll(list) { for (var i = 0; i < list.length; i++) set.add(list[i]); }
    scan.controls.forEach(function (el) {
      if (el.tagName !== 'INPUT' || el.type !== 'password' || !isShown(el, S)) return;
      if (el.form) { addAll(el.form.elements); return; }
      var best = el, node = parentOf(el);
      while (node && controlsIn(node).length <= 6) { best = node; node = parentOf(node); }
      if (best !== el) addAll(controlsIn(best));
    });
    scan.actions.forEach(function (el) {
      var form = el.form || (el.closest && el.closest('form'));
      if (!form || !isShown(el, S)) return;
      var isSubmit = (el.tagName === 'BUTTON' && attr(el, 'type').toLowerCase() !== 'button' && attr(el, 'type').toLowerCase() !== 'reset') ||
                     (el.tagName === 'INPUT' && (el.type === 'submit' || el.type === 'image'));
      if (isSubmit && ACCOUNT_WORDS.test(norm(actionText(el)))) addAll(form.elements);
    });
    return set;
  }

  function decide(u, c, S) {
    if (u.kind === 'file') return { status: 'attach' };
    var human = c.human.filter(function (t) { return labelNorm(t).length >= 2; });
    if ([c.label, c.aria, c.placeholder, c.group, c.near].map(norm).concat(c.attrs).some(function (t) { return HONEYPOT.test(t); })) return { status: 'skip' };
    var refusal = refusalFor(u, c);
    if (refusal) return { status: 'refuse', say: refusal.say };
    if (u.kind === 'password' || u.members.some(function (m) { return S.account.has(m); })) return { status: 'refuse', say: REFUSALS[0].say };
    if (human.some(function (t) { return t.length > 600; })) return { status: 'unsure', reason: 'the label is too long to be sure what it asks' };

    var hits = null, i;
    for (i = 0; i < human.length && !hits; i++) { var h = fieldsForText(human[i], c.block); if (h.length) hits = h; }
    if (!hits) {
      var lower = null, from = '';
      if (c.placeholder) { lower = fieldsForText(c.placeholder, c.block); from = 'placeholder'; }
      if (!lower || !lower.length) {
        lower = [];
        var ac = attr(u.el, 'autocomplete').toLowerCase().split(/\s+/).filter(function (t) { return AUTOCOMPLETE[t]; })[0];
        if (ac) lower = FIELDS.filter(function (f) { return f.key === AUTOCOMPLETE[ac]; });
        for (i = 0; i < c.attrs.length && !lower.length; i++) lower = fieldsForText(c.attrs[i], c.block, true);
        from = 'name';
      }
      var nearHits = c.near ? fieldsForText(c.near, c.block) : [];
      if (!lower.length) { lower = nearHits; from = 'near'; }
      if (!lower.length) return { status: 'none' };
      if (lower.length > 1) return { status: 'unsure', reason: 'could mean ' + keysOf(lower) };
      if (human.length) return { status: 'unsure', reason: 'label not recognised, though the field name suggests ' + lower[0].key };
      if (from !== 'near' && labelNorm(c.near).length >= 2 && nearHits.indexOf(lower[0]) < 0) {
        return { status: 'unsure', reason: 'text beside the field does not match its name (' + lower[0].key + ')' };
      }
      hits = lower;
    }
    if (hits.length > 1) return { status: 'unsure', reason: 'could mean ' + keysOf(hits) };
    var f = hits[0], key = f.key, raw = [c.label, c.aria, c.group, c.near].join(' ');

    if (f.yes_no) {
      if (NEGATIVE_PHRASING.test(norm(raw))) return { status: 'unsure', reason: 'question is phrased in the negative - answer it yourself' };
      var where = countryOf(raw) || String(S.options.country || '').toLowerCase();
      if (where !== 'uk' && where !== 'us') {
        return { status: 'unsure', reason: where ? 'asks about a country other than the UK or US' : 'does not say which country (pass options.country)' };
      }
      key = key + '_' + where;
    }
    var takes = u.kind === 'text' || u.kind === 'typeahead' ? 'text' : u.kind === 'area' || u.kind === 'rich' ? 'area'
      : u.kind === 'tick' || u.kind === 'customtick' ? 'tick' : 'choice';
    if (f.diversity && takes !== 'choice') return { status: 'refuse', say: 'left for you (diversity question, free text)' };
    if (f.takes.indexOf(takes) < 0) return { status: 'unsure', reason: 'this kind of field does not suit the ' + key + ' answer' };
    return { status: 'key', key: key, field: f };
  }
  function keysOf(list) { return list.map(function (f) { return f.key; }).join(' or '); }

  function customMatch(u, c, S) {
    var list = S.answers.custom;
    if (!Array.isArray(list) || u.kind === 'tick' || u.kind === 'checkgroup' || u.kind === 'customtick' || u.kind === 'file' || u.kind === 'password') return null;
    var label = c.human.filter(Boolean)[0] || c.near;
    if (!label || !norm(label)) return null;
    var found = [];
    list.forEach(function (entry) {
      if (!entry || entry.match == null) return;
      var re = asRegex(entry.match), ok;
      if (re) { re.lastIndex = 0; ok = re.test(label); }
      else { var needle = norm(entry.match); ok = !!needle && norm(label).indexOf(needle) >= 0; }
      if (ok) found.push(entry);
    });
    return found.length ? found : null;
  }

  /* A bare "Name" beside a bare "Date" is a signature block; a bare "Name" after the
   * name has already been asked is probably one too. Neither is filled. */
  function signatureBlocks(units, S) {
    var askedName = {};
    units.forEach(function (u) {
      if (!u.verdict || u.verdict.status !== 'key') return;
      var key = u.verdict.key, owner = uid(S, u.el.form || S.root);
      if (key === 'full_name') {
        var bare = /^(print |full |your )?name$/.test(labelNorm(u.ctx.human.filter(Boolean)[0] || u.ctx.near));
        var box = u.el.closest('fieldset,table,section') || parentOf(parentOf(u.el) || u.el);
        var datedNearby = units.some(function (o) {
          if (o === u || !o.ctx) return false;
          var ln = labelNorm(o.ctx.human.filter(Boolean)[0] || o.ctx.near);
          if (!/^(today s date|date|date signed|dated)$/.test(ln)) return false;
          return (box && box.contains(o.el)) || (!!u.ctx.heading && o.ctx.heading === u.ctx.heading);
        });
        if (bare && datedNearby) u.verdict = { status: 'refuse', say: 'left for you (looks like a signature block)' };
        else if (askedName[owner]) u.verdict = { status: 'unsure', reason: 'your name is asked again here - it may be a signature' };
      }
      if (key === 'full_name' || key === 'first_name' || key === 'last_name') askedName[owner] = true;
    });
  }

  /* Rows of a repeating block: the anchor is the sub-field that appears most often. */
  function assignRows(units, S) {
    ['employment', 'education'].forEach(function (block) {
      var mine = units.filter(function (u) {
        if (!u.verdict || u.verdict.status !== 'key') return false;
        return block === 'employment' ? u.verdict.field.block === 'employment' : !!EDUCATION_LIST[u.verdict.key];
      });
      if (!mine.length) return;
      var counts = {}, anchorKey = null;
      mine.forEach(function (u) { var k = u.verdict.key + (u.part ? '#' + u.part : ''); u.rowKey = k; counts[k] = (counts[k] || 0) + 1; });
      mine.forEach(function (u) { if (!anchorKey || counts[u.rowKey] > counts[anchorKey]) anchorKey = u.rowKey; });
      var anchors = mine.filter(function (u) { return u.rowKey === anchorKey; });
      mine.forEach(function (u) {
        var idx = anchors.indexOf(u);
        if (idx < 0) {
          for (var node = parentOf(u.el); node && idx < 0; node = parentOf(node)) {
            var inside = anchors.filter(function (a) { return node.contains(a.el); });
            if (inside.length === 1) idx = anchors.indexOf(inside[0]);
            else if (inside.length > 1) break;
          }
        }
        u.row = idx;
      });
      S[block + 'Rows'] = anchors.length;
    });
  }

  function Note(kind, text) { this.kind = kind; this.text = text; }

  /* The answer for a key. undefined/null = none on file; '' = leave blank on purpose. */
  function answerFor(u, S) {
    var a = S.answers, key = u.verdict.key, f = u.verdict.field;
    if (f.block === 'employment') {
      if (!Array.isArray(a.employment)) return undefined;
      if (u.row < 0) return new Note('unsure', 'could not tell which job this belongs to');
      var job = a.employment[u.row];
      if (!job) return new Note('skip');
      return job[key.split('.')[1]];
    }
    if (EDUCATION_LIST[key]) {
      if (Array.isArray(a.education)) {
        if (u.row < 0) return new Note('unsure', 'could not tell which course this belongs to');
        var ed = a.education[u.row];
        if (!ed) return new Note('skip');
        var v = ed[EDUCATION_LIST[key]];
        return v === undefined && key === 'graduation_date' ? ed.graduation_date : v;
      }
      if (u.row > 0) return new Note('unsure', 'the form asks for more than one course - enter this one yourself');
    }
    if (key === 'address_line1' && u.kind === 'area' && a.address_full != null) return a.address_full;
    return a[key];
  }

  /* =====================================================================
   * 5. WRITING VALUES  (and the single place anything is ever clicked)
   * ===================================================================== */

  function nativeProp(el, prop) {
    var win = winOf(el), proto = el.tagName === 'TEXTAREA' ? win.HTMLTextAreaElement.prototype
      : el.tagName === 'SELECT' ? win.HTMLSelectElement.prototype : win.HTMLInputElement.prototype;
    return Object.getOwnPropertyDescriptor(proto, prop);
  }
  function readValue(el) { return nativeProp(el, 'value').get.call(el); }
  function announce(el) {
    var Ev = winOf(el).Event;
    el.dispatchEvent(new Ev('input', { bubbles: true }));
    el.dispatchEvent(new Ev('change', { bubbles: true }));
    el.dispatchEvent(new Ev('blur', { bubbles: false }));
    el.dispatchEvent(new Ev('focusout', { bubbles: true }));
  }
  /* An inline handler, on the control or on anything around it, that looks able to
   * submit, move on or send. (Handlers attached from script cannot be seen.) */
  function inlineHandlerRisk(el, clicking) {
    var own = ['onclick', 'onchange', 'oninput', 'onblur', 'onfocusout', 'onmousedown', 'onmouseup', 'onpointerdown', 'onpointerup'];
    var up = clicking ? ['onclick', 'onchange', 'oninput', 'onfocusout', 'onmousedown', 'onmouseup'] : ['onchange', 'oninput', 'onfocusout'];
    var i, v;
    for (i = 0; i < own.length; i++) { v = attr(el, own[i]); if (v && RISKY_HANDLER.test(v)) return true; }
    for (var p = parentOf(el); p; p = parentOf(p)) {
      for (i = 0; i < up.length; i++) { v = attr(p, up[i]); if (v && RISKY_HANDLER.test(v)) return true; }
    }
    return false;
  }
  function writeValue(el, value) {
    nativeProp(el, 'value').set.call(el, value);
    announce(el);
  }

  function actionText(el) {
    return [textOf(el, 300), el.tagName === 'INPUT' ? el.value : '', attr(el, 'aria-label'), attr(el, 'title'), attr(el, 'alt')].join(' ');
  }
  /* Why an element must not be clicked, or '' if it may be. Only three things are ever
   * clicked: a radio or tick-box, a dropdown's opener, and an option inside its list. */
  function whyNotClick(el, purpose) {
    if (!el || el.nodeType !== 1) return 'not an element';
    var tag = el.tagName, role = roleOf(el), type = attr(el, 'type').toLowerCase();
    if (purpose === 'tick') {
      if (tag !== 'INPUT' || (el.type !== 'radio' && el.type !== 'checkbox')) return 'not a tick-box';
    } else {
      /* The one input that may be clicked: <input type=button> that opens a listbox (never submit/image/reset). */
      var dropInput = tag === 'INPUT' && purpose === 'open' && type === 'button' && (role === 'combobox' || attr(el, 'aria-haspopup') === 'listbox');
      if (!dropInput && (tag === 'A' || tag === 'AREA' || tag === 'SUMMARY' || tag === 'FORM' || tag === 'INPUT' || tag === 'LABEL')) return 'a link or button';
      if (tag === 'BUTTON' && !(type === 'button' || (type === '' && !el.form))) return 'a button that could submit';
      if (el.hasAttribute('href') || el.hasAttribute('formaction')) return 'a link';
      if (purpose === 'open') {
        if (role !== 'combobox' && attr(el, 'aria-haspopup') !== 'listbox') return 'not a dropdown';
        if (textOf(el, 400).length > 300) return 'it holds too much text to be a dropdown';
        if (SUBMIT_WORDS.test(norm(actionText(el))) || attrStrings(el).some(function (t) { return SUBMIT_ATTRS.test(t); })) return 'it reads like a submit button';
      } else if (purpose === 'option') {
        if (role !== 'option' || !el.closest('[role="listbox"]')) return 'not a list option';
      } else return 'unknown purpose';
    }
    if (inlineHandlerRisk(el, true)) return 'it, or something around it, may submit the form when changed';
    for (var p = parentOf(el); p; p = parentOf(p)) {
      var pt = p.tagName, pr = roleOf(p);
      if (pt === 'A' || pt === 'BUTTON' || pt === 'SUMMARY' || pr === 'button' || pr === 'link') return 'it sits inside a button or link';
    }
    return '';
  }
  function safeClick(el, purpose, S) {
    var why = whyNotClick(el, purpose);
    if (why) return why;
    S.clicks++;
    el.click();
    return '';
  }

  function item(u, key, reason) { return { label: u.label, key: key || null, reason: clean(reason, 300) }; }
  function put(S, list, u, key, reason) { var it = item(u, key, reason); S.report[list].push(it); return it; }
  /* Records a fill, with a re-check that the async entry point runs once the page has settled. */
  function putChecked(S, u, key, reason, stillOk) {
    var ok = stillOk();
    var it = put(S, ok ? 'filled' : 'failed', u, key, ok ? reason : 'the page changed or rejected the value - check it');
    if (ok) S.checks.push({ item: it, ok: stillOk });
  }

  function isPlaceholderOption(o) {
    var n = norm(o.text);
    if (!n || /^(please )?(select|choose|pick)\b/.test(n) || /^(none selected|not selected|no selection|make a selection|day|month|year|dd|mm|yyyy)$/.test(n)) return true;
    return o.value === '' && o.index === 0;
  }
  function isPlaceholderText(n) {
    return !n || /^(please )?(select|choose|pick)\b/.test(n) || /^(none selected|not selected|no selection|make a selection|none)$/.test(n);
  }

  function dateFormatFor(el, c) {
    if (el.type === 'date') return ['YYYY', '-', 'MM', '-', 'DD'];
    if (el.type === 'month') return ['YYYY', '-', 'MM'];
    var hints = [attr(el, 'placeholder'), attr(el, 'data-format'), attr(el, 'data-date-format'), attr(el, 'title'), describedBy(el), c.label, c.aria, c.near, c.group], i, f;
    for (i = 0; i < hints.length; i++) if ((f = formatFromText(hints[i]))) return f;
    if ((f = formatFromPattern(attr(el, 'pattern')))) return f;
    for (i = 0; i < hints.length; i++) if ((f = formatFromExample(hints[i]))) return f;
    var ln = norm(c.label || c.aria || c.near || c.group);
    if (/\byear\b/.test(ln) && !/\b(date|month|day)\b/.test(ln)) return ['YYYY'];
    return null;
  }
  function asksForDate(el, c) {
    return el.type === 'date' || el.type === 'month' || !!formatFromPattern(attr(el, 'pattern')) ||
      [attr(el, 'placeholder'), c.label, c.aria, c.near].some(function (t) { return !!formatFromText(t); });
  }

  function fillText(u, c, key, value, isDate, S) {
    var el = u.el, target;
    if (Array.isArray(value)) value = value.filter(function (v) { return typeof v === 'string' && !asRegex(v); })[0];
    if (value == null) return put(S, 'unanswered', u, key, 'no answer on file');
    if (isDate) {
      var parsed = parseDate(value);
      if (!parsed) return put(S, 'unsure', u, key, 'your answer is not a date I can read (use YYYY-MM-DD)');
      var part = u.part || datePartFromAttrs(c.attrs);
      if (part) {
        if (part === 'year') target = String(parsed.y);
        else if (part === 'month') target = parsed.m == null ? null : (norm(attr(el, 'placeholder')) === 'm' ? String(parsed.m) : pad2(parsed.m));
        else target = parsed.d == null ? null : (norm(attr(el, 'placeholder')) === 'd' ? String(parsed.d) : pad2(parsed.d));
        if (target == null) return put(S, 'unsure', u, key, 'your answer has no ' + part);
      } else {
        var fmt = dateFormatFor(el, c);
        if (!fmt) return put(S, 'unsure', u, key, 'cannot tell which date format this field wants');
        target = formatDate(parsed, fmt);
        if (target == null) return put(S, 'unsure', u, key, 'your answer is less exact than the date this field wants');
      }
    } else {
      target = typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value);
      target = target.replace(/\r\n?/g, '\n').trim();
      if (u.kind === 'text' && /\n/.test(target)) return put(S, 'unsure', u, key, 'the answer has several lines but the field takes one');
      if (el.type === 'number' && !/^-?\d+(\.\d+)?$/.test(target)) return put(S, 'unsure', u, key, 'the field wants a number');
      if (el.type === 'url' && !/^[a-z][a-z0-9+.\-]*:/i.test(target)) target = 'https://' + target;
    }
    if (el.readOnly) return put(S, 'unsure', u, key, 'the field is read-only - fill it yourself');
    if (el.maxLength > 0 && target.length > el.maxLength) return put(S, 'unsure', u, key, 'the answer is longer than the field allows (' + el.maxLength + ' characters)');
    if (inlineHandlerRisk(el)) return put(S, 'unsure', u, key, 'the field may submit the form when changed');
    var current = readValue(el);
    if (current.trim() !== '' && S.options.overwrite !== true) {
      if (current === target) return put(S, 'filled', u, key, 'already correct');
      return put(S, 'already_filled', u, key, 'already has "' + clean(current, 60) + '"');
    }
    if (current !== target) writeValue(el, target);
    var it = put(S, 'filled', u, key, 'filled');
    function stillOk() { return readValue(el) === target; }
    if (!stillOk()) { moveTo(S, it, 'failed', 'the page changed or rejected the value - check it'); return it; }
    if (el.validity && !el.validity.valid && (el.validity.typeMismatch || el.validity.patternMismatch || el.validity.badInput)) {
      moveTo(S, it, 'failed', 'written, but the form says the format is wrong - check it');
      return it;
    }
    S.checks.push({ item: it, ok: stillOk });
    return it;
  }
  function moveTo(S, it, list, reason) {
    ['filled', 'failed'].forEach(function (name) { var i = S.report[name].indexOf(it); if (i >= 0) S.report[name].splice(i, 1); });
    it.reason = clean(reason, 300);
    S.report[list].push(it);
  }

  function noOption(S, u, key, found, opts) {
    if (found.many) return put(S, 'unsure', u, key, 'more than one option fits: ' + listOptions(found.many));
    return put(S, 'unsure', u, key, 'no matching option' + (found.why ? ' (' + found.why + ')' : '') + '; options: ' + listOptions(opts));
  }

  function fillSelect(u, c, key, value, isDate, S) {
    var el = u.el;
    if (el.multiple) return put(S, 'unsure', u, key, 'multi-select list - choose yourself');
    var opts = realOptions(el);
    var found = findOption(opts, value, isDate, isDate ? (u.part || null) : null);
    var cur = el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null, has = cur && !isPlaceholderOption(cur);
    if (has && S.options.overwrite !== true) {
      if (found.pick && found.pick.el === cur) return put(S, 'filled', u, key, 'already correct');
      return put(S, 'already_filled', u, key, 'already has "' + clean(cur.text, 60) + '"');
    }
    if (!found.pick) return noOption(S, u, key, found, opts);
    if (inlineHandlerRisk(el)) return put(S, 'unsure', u, key, 'the list may submit the form when changed');
    var idx = found.pick.index;
    if (el.selectedIndex !== idx) { nativeProp(el, 'selectedIndex').set.call(el, idx); announce(el); }
    putChecked(S, u, key, 'chose "' + clean(found.pick.text, 60) + '"', function () { return el.selectedIndex === idx; });
  }

  function fillTicks(u, c, key, value, isDate, S) {
    var opts = u.members.map(function (m, i) { return { el: m, text: c.optionLabels[i] || m.value, value: m.value }; });
    var found = findOption(opts, value, isDate, null);
    var checked = u.members.filter(function (m) { return m.checked; });
    if (checked.length && S.options.overwrite !== true) {
      if (found.pick && checked.length === 1 && checked[0] === found.pick.el) return put(S, 'filled', u, key, 'already correct');
      return put(S, 'already_filled', u, key, 'already has an option chosen');
    }
    if (!found.pick) return noOption(S, u, key, found, opts);
    var target = found.pick.el;
    if (!target.checked) {
      var why = safeClick(target, 'tick', S);
      if (why) return put(S, 'unsure', u, key, 'not ticked: ' + why);
      announceBlur(target);
    }
    if (u.kind === 'checkgroup' && S.options.overwrite === true) {
      checked.forEach(function (m) { if (m !== target && m.checked && !whyNotClick(m, 'tick')) safeClick(m, 'tick', S); });
    }
    putChecked(S, u, key, 'chose "' + clean(found.pick.text, 60) + '"', function () { return target.checked; });
  }
  function announceBlur(el) {
    var Ev = winOf(el).Event;
    el.dispatchEvent(new Ev('blur', { bubbles: false }));
    el.dispatchEvent(new Ev('focusout', { bubbles: true }));
  }

  function fillTick(u, c, key, value, S) {
    var el = u.el, yn = yesNo(value);
    if (!yn) return put(S, 'unsure', u, key, 'a tick-box needs a yes or no answer');
    var want = yn === 'yes';
    if (el.checked && S.options.overwrite !== true) {
      return want ? put(S, 'filled', u, key, 'already correct') : put(S, 'already_filled', u, key, 'already ticked, but your answer is No');
    }
    if (el.checked !== want) {
      var why = safeClick(el, 'tick', S);
      if (why) return put(S, 'unsure', u, key, 'not ticked: ' + why);
      announceBlur(el);
    }
    putChecked(S, u, key, want ? 'ticked (Yes)' : 'left unticked (No)', function () { return el.checked === want; });
  }

  /* ---- custom dropdowns: open, pick the matching option, check what is displayed ---- */
  function shownListboxes(el, S) {
    var doc = el.ownerDocument, all = [], out = [];
    function grab(scopeNode) {
      var lbs = scopeNode.querySelectorAll('[role="listbox"]');
      for (var i = 0; i < lbs.length; i++) all.push(lbs[i]);
    }
    grab(doc);
    var rootNode = el.getRootNode();
    if (rootNode !== doc && rootNode.querySelectorAll) grab(rootNode);
    S.hide = new Map(); S.shown = new Map(); /* the page has just changed; forget what was visible */
    all.forEach(function (lb) { if (isShown(lb, S)) out.push(lb); });
    return out;
  }
  function listboxFor(trigger, before, S) {
    var rootNode = trigger.getRootNode(), ids = (attr(trigger, 'aria-controls') + ' ' + attr(trigger, 'aria-owns')).split(/\s+/), i, lb;
    var now = shownListboxes(trigger, S);
    for (i = 0; i < ids.length; i++) {
      if (!ids[i]) continue;
      lb = (rootNode.getElementById && rootNode.getElementById(ids[i])) || trigger.ownerDocument.getElementById(ids[i]);
      if (lb && now.indexOf(lb) >= 0) return lb;
    }
    var fresh = now.filter(function (x) { return before.indexOf(x) < 0; });
    return fresh.length === 1 ? fresh[0] : null;
  }
  function dropdownOptions(listbox, S) {
    if (!listbox) return [];
    return Array.prototype.filter.call(listbox.querySelectorAll('[role="option"]'), function (o) {
      return attr(o, 'aria-disabled') !== 'true' && isShown(o, S);
    }).map(function (o) { return { el: o, text: textOf(o, 300), value: attr(o, 'data-value') }; })
      .filter(function (o) { return !isPlaceholderText(norm(o.text)); });
  }
  function dropdownShows(trigger) {
    if (trigger.tagName === 'INPUT') {
      /* <input type=button>: the choice is its value, or is printed in its label beside the placeholder */
      if (trigger.value && trigger.value.trim()) return trigger.value.trim();
      var lab = trigger.labels && trigger.labels[0];
      if (!lab) return '';
      var t = textOf(lab, 300), rootNode = trigger.getRootNode();
      /* take away the label's own wording (the aria-labelledby text), leaving the chosen option */
      attr(trigger, 'aria-labelledby').split(/\s+/).forEach(function (id) {
        var n = id && rootNode.getElementById ? rootNode.getElementById(id) : null;
        var w = n ? textOf(n, 300) : '';
        if (w && t.indexOf(w) >= 0) t = t.replace(w, '');
      });
      return t.replace(/^\s*(please )?(select|choose|pick)( one| an? (option|item|value))?\s*/i, '').trim();
    }
    return textOf(trigger, 300);
  }
  function closeDropdown(trigger, listbox, S) {
    S.hide = new Map(); S.shown = new Map();
    var open = listbox ? isShown(listbox, S) : attr(trigger, 'aria-expanded') === 'true';
    if (open && !whyNotClick(trigger, 'open')) safeClick(trigger, 'open', S);
    S.hide = new Map(); S.shown = new Map();
  }
  /* Long lists (universities, countries) often show only the first few options until you type
   * in their search box. Find that box beside the open listbox. */
  function listSearchBox(listbox) {
    for (var n = listbox, i = 0; n && i < 4; n = parentOf(n), i++) {
      var box = n.querySelector && n.querySelector('input[type="search"],input[role="combobox"],input[aria-autocomplete="list"]');
      if (box && box !== listbox) return box;
    }
    return null;
  }
  function typeSearch(box, text) {
    var set = nativeProp(box, 'value').set;
    set.call(box, text);
    box.dispatchEvent(new (winOf(box).Event)('input', { bubbles: true }));
  }
  /* When no shown option fits, type each plain-text answer into the list's search box in turn. */
  function searchThenPick(u, key, value, isDate, opened, S) {
    var opts = dropdownOptions(opened.listbox, S);
    if (findOption(opts, value, isDate, null).pick || isDate) return Promise.resolve(dropdownPick(u, key, value, isDate, opened, S));
    var box = opened.listbox && listSearchBox(opened.listbox);
    var terms = (Array.isArray(value) ? value : [value]).filter(function (t) { return typeof t === 'string' && !asRegex(t) && t.trim(); });
    if (!box || !terms.length) return Promise.resolve(dropdownPick(u, key, value, isDate, opened, S));
    var i = 0;
    function next() {
      if (i >= terms.length) { typeSearch(box, ''); return Promise.resolve(dropdownPick(u, key, value, isDate, opened, S)); }
      var term = terms[i++].replace(/\s*[\u2013\u2014-].*$/, '').slice(0, 40);
      typeSearch(box, term);
      return waitFor(function () { return findOption(dropdownOptions(opened.listbox, S), value, isDate, null).pick; }, 700)
        .then(function (hit) { return hit ? dropdownPick(u, key, value, isDate, opened, S) : next(); });
    }
    return next();
  }
  function dropdownPick(u, key, value, isDate, opened, S) {
    var trigger = u.el, opts = dropdownOptions(opened.listbox, S);
    var found = findOption(opts, value, isDate, null);
    if (!found.pick) { closeDropdown(trigger, opened.listbox, S); noOption(S, u, key, found, opts); return null; }
    var why = safeClick(found.pick.el, 'option', S);
    if (why) { closeDropdown(trigger, opened.listbox, S); put(S, 'unsure', u, key, 'option not chosen: ' + why); return null; }
    return found.pick;
  }
  function dropdownVerify(u, key, pick, opened, S) {
    var trigger = u.el;
    closeDropdown(trigger, opened.listbox, S);
    putChecked(S, u, key, 'chose "' + clean(pick.text, 60) + '"', function () {
      var shows = norm(dropdownShows(trigger)), want = norm(pick.text);
      return shows === want || (want.length > 2 && shows.indexOf(want) >= 0);
    });
  }
  function dropdownOpen(u, key, S) {
    var trigger = u.el, why = whyNotClick(trigger, 'open');
    if (why) { put(S, 'unsure', u, key, 'dropdown not opened: ' + why); return null; }
    var before = shownListboxes(trigger, S);
    safeClick(trigger, 'open', S);
    return { before: before, listbox: listboxFor(trigger, before, S) };
  }
  function fillDropdown(u, c, key, value, isDate, S) {
    var trigger = u.el, shows = dropdownShows(trigger), blocked = whyNotClick(trigger, 'open');
    if (blocked) return put(S, 'unsure', u, key, 'dropdown not opened: ' + blocked);
    if (!isPlaceholderText(norm(shows)) && S.options.overwrite !== true) {
      var same = findOption([{ text: shows, value: '' }], value, isDate, null).pick;
      return put(S, same ? 'filled' : 'already_filled', u, key, same ? 'already correct' : 'already has "' + clean(shows, 60) + '"');
    }
    if (S.mayDefer) {
      S.deferred.push(function () {
        var opened = dropdownOpen(u, key, S);
        if (!opened) return Promise.resolve();
        return waitFor(function () {
          opened.listbox = opened.listbox || listboxFor(trigger, opened.before, S);
          return dropdownOptions(opened.listbox, S).length > 0;
        }, 1000).then(function (ready) {
          if (!ready) { closeDropdown(trigger, opened.listbox, S); put(S, 'failed', u, key, 'the dropdown did not open - choose it yourself'); return null; }
          return searchThenPick(u, key, value, isDate, opened, S).then(function (pick) {
          if (!pick) return null;
          return waitFor(function () { return norm(dropdownShows(trigger)).indexOf(norm(pick.text)) >= 0; }, 400)
            .then(function () { dropdownVerify(u, key, pick, opened, S); });
          });
        });
      });
      return;
    }
    var opened = dropdownOpen(u, key, S);
    if (!opened) return;
    if (!dropdownOptions(opened.listbox, S).length) {
      closeDropdown(trigger, opened.listbox, S);
      return put(S, 'failed', u, key, 'the dropdown did not open - choose it yourself');
    }
    var pick = dropdownPick(u, key, value, isDate, opened, S);
    if (pick) dropdownVerify(u, key, pick, opened, S);
  }

  function fillUnit(u, c, key, value, isDate, S) {
    switch (u.kind) {
      case 'text': case 'area': return fillText(u, c, key, value, isDate, S);
      case 'select': return fillSelect(u, c, key, value, isDate, S);
      case 'radio': case 'checkgroup': return fillTicks(u, c, key, value, isDate, S);
      case 'tick': return fillTick(u, c, key, value, S);
      case 'dropdown': return fillDropdown(u, c, key, value, isDate, S);
      case 'typeahead': return put(S, 'unsure', u, key, 'search-as-you-type box - choose it yourself');
      case 'rich': return put(S, 'unsure', u, key, 'rich-text box - paste it yourself');
      default: return put(S, 'unsure', u, key, 'custom tick-box - set it yourself');
    }
  }

  function act(u, S) {
    var v = u.verdict, c = u.ctx, key;
    if (v.status === 'skip') return;
    if (v.status === 'attach') {
      var n = norm([c.label, c.aria, c.near, c.title, c.label || c.aria ? '' : c.heading].join(' ')) + ' ' + c.attrs.join(' ');
      var what = /\b(cover|covering|motivation)\b/.test(n) ? 'attach your cover letter here'
        : /\b(cv|resume|curriculum)\b/.test(n) ? 'attach your CV here' : 'attach the file here yourself';
      return put(S, 'attach', u, /\bcover/.test(n) ? 'cover_letter_file' : /\b(cv|resume|curriculum)\b/.test(n) ? 'cv_file' : null, what);
    }
    if (v.status === 'refuse') return put(S, 'left_for_you', u, null, v.say);
    /* A prepared answer marked "override" names its question exactly; it beats a guess from the
       standing keys (e.g. "available for the full duration?" is not the availability date). */
    var over = (customMatch(u, c, S) || []).filter(function (e) { return e.override === true; });
    if (over.length === 1 && over[0].answer != null && over[0].answer !== '') return fillUnit(u, c, 'custom', over[0].answer, false, S);
    if (v.status === 'unsure') return put(S, 'unsure', u, null, v.reason);
    if (v.status === 'none') {
      var customs = customMatch(u, c, S);
      if (!customs) return put(S, 'unanswered', u, null, 'not recognised - no standing answer');
      if (customs.length > 1) return put(S, 'unsure', u, 'custom', 'more than one prepared answer matches this question');
      if (customs[0].answer == null) return put(S, 'unanswered', u, 'custom', 'no answer on file');
      if (customs[0].answer === '') return put(S, 'left_blank', u, 'custom', 'left blank on purpose');
      return fillUnit(u, c, 'custom', customs[0].answer, false, S);
    }
    key = v.key;
    var value = answerFor(u, S);
    if (value instanceof Note) {
      if (value.kind === 'skip') return;
      return put(S, 'unsure', u, key, value.text);
    }
    if (value === undefined || value === null) return put(S, 'unanswered', u, key, 'no answer on file');
    if (typeof value === 'object' && !Array.isArray(value) && !(value instanceof RegExp)) {
      return put(S, 'unsure', u, key, 'the answer on file is not text');
    }
    if (value === '') return put(S, 'left_blank', u, key, 'left blank on purpose');
    /* a free-text key ("availability") is a date when the field asks for one, or when the
       answer is in machine form - then a field that shows no format is left as unsure */
    var isDate = !!v.field.date || (!!v.field.date_if_asked && u.kind === 'text' &&
      (asksForDate(u.el, c) || (typeof value === 'string' && /^\d{4}-\d{2}(-\d{2})?$/.test(value.trim()))));
    if (v.field.diversity && u.kind !== 'select' && u.kind !== 'radio' && u.kind !== 'checkgroup' && u.kind !== 'dropdown') {
      return put(S, 'left_for_you', u, key, 'left for you (diversity question)');
    }
    /* the same question asked twice: fill the first, flag the rest */
    if (!v.field.block && !(EDUCATION_LIST[key] && Array.isArray(S.answers.education))) {
      var owner = uid(S, u.el.form || S.root), sk = owner + '|' + key + '|' + (u.part || '');
      var confirmField = CONFIRM_FIELD.test(norm(c.human.join(' ') + ' ' + c.near));
      if (S.seen[sk] && !confirmField) return put(S, 'unsure', u, key, 'asked more than once on this form - check this one yourself');
      var R = S.report, had = R.filled.length + R.failed.length + R.already_filled.length + S.deferred.length;
      fillUnit(u, c, key, value, isDate, S);
      if (R.filled.length + R.failed.length + R.already_filled.length + S.deferred.length > had) S.seen[sk] = true;
      return;
    }
    return fillUnit(u, c, key, value, isDate, S);
  }

  /* =====================================================================
   * 6. THE PASS
   * ===================================================================== */

  function countActions(scan, root, S) {
    var seen = 0, more = false;
    scan.actions.forEach(function (el) {
      var tag = el.tagName, type = attr(el, 'type').toLowerCase();
      if (tag === 'INPUT' && ['submit', 'image', 'button', 'reset'].indexOf(el.type) < 0) return;
      if (!isShown(el, S)) return;
      var text = norm(actionText(el));
      var native = (tag === 'BUTTON' && type !== 'button' && type !== 'reset' && !!el.form) || (tag === 'INPUT' && (el.type === 'submit' || el.type === 'image'));
      var next = NEXT_WORDS.test(text);
      if (native || next || (text.length <= 60 && SUBMIT_WORDS.test(text))) seen++;
      if (next) more = true;
    });
    try {
      var cur = root.querySelector('[aria-current="step"]');
      if (cur && cur.nextElementSibling) more = true;
      var bar = root.querySelector('[role="progressbar"][aria-valuenow][aria-valuemax]');
      if (bar && +attr(bar, 'aria-valuenow') < +attr(bar, 'aria-valuemax')) more = true;
      var host = root.body || (root.nodeType === 1 ? root : null);
      var m = host ? /\bstep\s+(\d+)\s+(?:of|\/)\s+(\d+)\b/i.exec(String(host.innerText || '').slice(0, 200000)) : null;
      if (m && +m[1] < +m[2]) more = true;
    } catch (e) { /* a step indicator is a nicety, not a requirement */ }
    S.report.submit_controls_seen = seen;
    S.report.more_steps = more;
  }

  function runPass(rootArg, answers, options, mayDefer) {
    var root = rootArg || (typeof document !== 'undefined' ? document : null);
    if (!root || typeof root.querySelectorAll !== 'function') throw new Error('formfill: needs a document or element to work on');
    var S = newSession(root, answers && typeof answers === 'object' ? answers : {}, options || {});
    S.mayDefer = !!mayDefer;
    var scan = collect(root);
    S.account = accountFields(scan, S);
    var units = buildUnits(scan.controls, S);
    units.forEach(function (u) { u.ctx = describe(u, S); u.verdict = decide(u, u.ctx, S); });
    signatureBlocks(units, S);
    assignRows(units, S);
    countActions(scan, root, S);
    units.forEach(function (u) { act(u, S); });
    if (Array.isArray(S.answers.employment) && S.employmentRows && S.answers.employment.length > S.employmentRows) {
      S.report.unanswered.push({ label: 'Employment history', key: 'employment',
        reason: (S.answers.employment.length - S.employmentRows) + ' more job(s) not entered - the form shows ' + S.employmentRows + ' block(s)' });
    }
    if (scan.blockedFrames.some(function (f) { var r = f.getBoundingClientRect(); return r.width >= 100 && r.height >= 40 && isShown(f, S); })) {
      S.report.unsure.push({ label: 'embedded frame', key: null, reason: 'part of the page is in a frame I cannot read - check it yourself' });
    }
    return S;
  }

  function sleep(ms) { return new Promise(function (resolve) { setTimeout(resolve, Math.max(0, ms || 0)); }); }
  function waitFor(test, ms) {
    var until = Date.now() + ms;
    return new Promise(function (resolve) {
      (function poll() {
        var ok = false;
        try { ok = !!test(); } catch (e) { ok = false; }
        if (ok) return resolve(true);
        if (Date.now() >= until) return resolve(false);
        setTimeout(poll, 40);
      })();
    });
  }

  /* Waits options.waitMs for late fields, fills, lets the page settle, then re-reads every value. */
  function fillFormAsync(root, answers, options) {
    options = options || {};
    return sleep(options.waitMs).then(function () {
      var S = runPass(root, answers, options, true);
      var chain = Promise.resolve();
      S.deferred.forEach(function (step) { chain = chain.then(step); });
      return chain.then(function () { return sleep(options.settleMs == null ? 60 : options.settleMs); }).then(function () {
        S.checks.forEach(function (chk) {
          var ok = false;
          try { ok = chk.ok(); } catch (e) { ok = false; }
          if (!ok && S.report.filled.indexOf(chk.item) >= 0) moveTo(S, chk.item, 'failed', 'the page changed the value back - enter it yourself');
        });
        return S.report;
      });
    });
  }

  /* Main entry. Returns the report; with options.waitMs > 0 returns a Promise of it. */
  function fillForm(root, answers, options) {
    if (options && options.waitMs > 0) return fillFormAsync(root, answers, options);
    return runPass(root, answers, options, false).report;
  }

  /* The report as a few plain lines. */
  function formatReport(r) {
    var lines = [];
    function section(title, list) {
      if (!list || !list.length) return;
      lines.push(title + ' (' + list.length + ')');
      list.forEach(function (it) { lines.push('  - ' + it.label + ': ' + it.reason); });
    }
    section('Filled', r.filled); section('Left for you', r.left_for_you); section('Attach', r.attach);
    section('Not sure', r.unsure); section('Failed', r.failed); section('Already filled', r.already_filled);
    section('No answer', r.unanswered); section('Left blank on purpose', r.left_blank);
    if (r.more_steps) lines.push('More steps follow - I did not press Next.');
    lines.push('Submit-type controls seen: ' + r.submit_controls_seen + ' (none pressed).');
    return lines.join('\n');
  }

  return {
    fillForm: fillForm, fillFormAsync: fillFormAsync, formatReport: formatReport,
    FIELDS: FIELDS, REFUSALS: REFUSALS, SAME_MEANING: SAME_MEANING,
    _: { norm: norm, attrNorm: attrNorm, labelNorm: labelNorm, clean: clean, yesNo: yesNo, parseDate: parseDate,
         formatFromText: formatFromText, formatFromPattern: formatFromPattern, formatFromExample: formatFromExample,
         formatDate: formatDate, findOption: findOption, refusalForTexts: refusalForTexts, fieldsForText: fieldsForText,
         countryOf: countryOf, optionsShape: optionsShape }
  };
});

;(async () => { const r = await window.__formfill.fillForm(document, {"first_name": "Francois", "last_name": "Guy", "full_name": "Francois Guy", "email": "francoisdguy@gmail.com", "phone": "+44 7886 191376", "address_line1": "28 Martin Lane", "city": "London", "postcode": "EC4R 0DR", "country": "United Kingdom", "linkedin": "linkedin.com/in/francoisdguy", "right_to_work_uk": "yes", "needs_sponsorship_uk": "no", "right_to_work_us": "yes", "needs_sponsorship_us": "no", "university": "Durham University", "degree": "BSc Finance", "degree_class": "First", "graduation_date": "2026-07-02", "current_course": "MSc Real Estate Economics and Finance, London School of Economics and Political Science", "current_course_end": "2027-08-31", "availability": "September 2027, on completion of the MSc", "notice_period": "None", "salary_expectation": "", "how_heard": ["LinkedIn", "/linkedin/", "/job board|jobs board|job site|online job/", "/website|online|internet|web search/", "/indeed|glassdoor|bright network|targetjobs|gradcracker|prospects|milkround/"], "gender": "Male", "ethnicity": ["Black Caribbean", "Black or Black British - Caribbean", "Black / African / Caribbean / Black British - Caribbean", "/black.*caribbean|caribbean.*black/i", "Mixed - White and Black Caribbean", "/mixed.*black caribbean/i", "Black or African American"], "disability": "No", "employment": [{"employer": "Meridian Financial Group", "title": "Credit & Underwriting Analyst", "start": "2026-06-01", "end": "2026-09-01", "description": "Private real estate mortgage fund, Providenciales, TCI."}, {"employer": "Meridian Financial Group", "title": "Credit & Underwriting Analyst", "start": "2025-06-01", "end": "2025-09-01", "description": "Private real estate mortgage fund, Providenciales, TCI."}, {"employer": "Coriats HSMA", "title": "Compliance Assistant", "start": "2024-07-01", "end": "2024-09-01", "description": "Providenciales, TCI."}, {"employer": "Baker Tilly", "title": "Accounting Intern", "start": "2022-06-01", "end": "2022-07-01", "description": "Providenciales, TCI."}], "custom": [{"match": "Current studies", "answer": "MSc Real Estate Economics and Finance, London School of Economics and Political Science, September 2026 to 31 August 2027"}, {"match": "Degree", "answer": "BSc Finance, Durham University (St Chad's College), First Class Honours, awarded 2 July 2026"}, {"match": "Dissertation", "answer": "Demand-Pull vs. Cost-Push Inflation and the Dynamic Inflation Beta of UK REITs, 2005-2024 (78%)"}, {"match": "Employment 1", "answer": "Meridian Financial Group (a private real estate mortgage fund), Providenciales, TCI - Credit & Underwriting Analyst - June to September 2026"}, {"match": "Employment 2", "answer": "Meridian Financial Group (a private real estate mortgage fund), Providenciales, TCI - Credit & Underwriting Analyst - June to September 2025"}, {"match": "Employment 4", "answer": "Coriats HSMA, Providenciales, TCI - Compliance Assistant - July to September 2024"}, {"match": "Why responsible investment?", "answer": "My dissertation, marked 78%, asked what inflation does to UK REITs, and the answer depended on what was causing it. That is how I would approach ESG research: test whether a factor is financially material, and under what conditions, rather than assume it is. My work at Meridian Financial Group, a private real estate mortgage fund, showed me the lender's side of the same point. I conducted site visits, monitored construction loans after closing and helped identify budget shortfalls early, when advising the borrower could still change the outcome. Stewardship applies that thinking to companies: an investor stays involved after the money has gone in."}, {"match": "/why (do you want to |would you like to |are you )?(join|work (for|at|with)|apply (to|for)|choose|interested in) (us|our|the (firm|company|bank|fund|team|group))|why us\\b|why (this|our) (firm|company|organisation|organization)|why .*legal\\ \\&\\ general/i", "answer": "L&G's Climate Impact Pledge covers more than 5,000 companies across 20 climate-critical sectors and backs engagement with voting consequences, so the research has to stand up to challenge from the companies it concerns. L&G also owns UK property directly and has set a net zero target of 2050 or sooner for those assets. With a real estate background, I would value learning stewardship where it covers both listed companies and private markets."}, {"match": "/why (this|the|our) (role|position|programme|program|scheme|internship)|why (are you|do you want to) appl(y|ying) for (this|the) (role|position|programme|scheme)/i", "answer": "The rotations cover both halves of the work: Responsible Investment, where sustainability is built into investment decisions and portfolio monitoring, and Stewardship and ESG Research, where companies are researched, engaged and voted on. I have done property research and credit due diligence, but I have not worked in ESG research or voting, and a programme with a funded professional qualification is the right way to learn them properly."}, {"match": "Tell us about a time you used data or analysis to solve a problem", "answer": "For my dissertation I wanted to know whether UK listed real estate protects investors from inflation. I built a three-stage econometric framework in Stata and Python: a structural VAR to separate demand-pull from cost-push inflation, DCC-MGARCH to estimate how the relationship changed over time, and threshold regression to find where it broke. The result was a tipping point at 4% annualised inflation: below it, UK REITs preserved real value; above it, the monetary policy response neutralised the hedge. The dissertation was marked 78%."}, {"match": "Tell us about working with others and managing priorities", "answer": "As President of Durham's African-Caribbean Society I led a 12-member committee and a 200-student society while studying for my degree. We ran the Multicultural Ball for 600 attendees, which raised £30k in ticket revenue, and I worked across financial planning, vendor negotiations and sponsorship. I graduated with a First in Finance."}, {"match": "Ethnicity", "answer": "Black Caribbean - pick the first the form offers: Black Caribbean; else Mixed - White and Black Caribbean"}, {"match": "/\\b(select|which|choose)\\b.{0,30}\\b(university|institution)\\b|\\buniversity you.{0,20}graduat/", "answer": ["London School of Economics", "/london school of economics|\\bLSE\\b/", "Durham University", "/\\bdurham\\b/", "Other – not listed", "/other.{0,5}not listed|not listed|not in (the )?list/"], "override": true}, {"match": "/\\b(faculty|field of study|area of study|subject area|degree subject|discipline|major)\\b/", "answer": ["Finance", "/^finance\\b/", "Economics", "/^business\\b/"], "override": true}, {"match": "/\\bavailable\\b.{0,30}\\b(full|whole|entire) (duration|length|programme|program)\\b/", "answer": "Yes", "override": true}, {"match": "/\\b(preferred|earliest|desired|intended)\\b.{0,15}\\bstart\\b|\\bwhen (can|could|would) you (start|join)\\b/", "answer": ["/sep\\w* 2027/", "/(autumn|fall) 2027/", "/late 2027|2027.{0,5}\\(?jul/", "/^2027$/"], "override": true}, {"match": "/\\b(previously|ever|before)\\b.{0,25}\\b(employed|worked)\\b.{0,10}\\b(by|for|at)\\b/", "answer": "No", "override": true}, {"match": "/\\b(gcses?|igcses?|a[- ]?levels?|as[- ]levels?)\\b/", "answer": ["N/A", "/^n\\/?a$|not applicable/"], "override": true}], "cover_letter": "Dear Hiring Team,\n\nPlease consider me for the Graduate - Responsible Investment Programme in London, starting in September 2027. I bring real estate research experience, an econometrics dissertation on listed real estate, and working experience of monitoring an investment after the money has gone in.\n\nMy dissertation, marked 78%, asked whether UK REITs protect investors from inflation. I built a three-stage framework in Stata and Python and found a tipping point at 4% annualised inflation: below it REITs preserved real value, and above it the monetary policy response neutralised the hedge. The lesson I took from it is that a relationship investors treat as fixed often holds only under certain conditions. I would bring the same question to ESG research: when is this factor financially material, and what is the evidence?\n\nAt Meridian Financial Group, a private real estate mortgage fund, I produced the market research, comparables and feasibility analysis feeding lending decisions, and presented my recommendations directly to the Managing Director. I also conducted site visits as part of ongoing construction monitoring, where a budget shortfall found early could still be put right by advising the borrower. At Coriats HSMA I verified client identity and source-of-funds documentation, and validated portfolio data for more than 30 HNW clients. Both roles taught me to check the evidence before relying on it.\n\nL&G's Climate Impact Pledge covers more than 5,000 companies across 20 climate-critical sectors and backs engagement with voting sanctions, which means the research behind it has to stand up to challenge. L&G also owns UK property directly, with a target of net zero by 2050 or sooner. I have not yet worked in stewardship or voting, and rotating through Responsible Investment and Stewardship and ESG Research, across public and private markets, is how I would like to learn it.\n\nI am studying an MSc in Real Estate Economics and Finance at LSE, which finishes on 31 August 2027, and I can start in September 2027. Thank you for considering my application.\n\nYours sincerely,\n\nFrancois Guy"}, {"country": "uk", "waitMs": 1500}); return window.__formfill.formatReport(r); })();
