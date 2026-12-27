"""Render reviewed research and reconcile only the coordinator's issue section."""
import hashlib
from pathlib import PurePosixPath

from auto_host import require

SECTIONS = ('scope', 'research', 'tenets', 'criteria', 'risks', 'tests')
PREFIX = '<!-- auto/description/'
BEGIN = PREFIX + 'v1 -->'
END = PREFIX + 'end -->'
RECEIPT = '<!-- auto/plan-body/v1 '
APPROVED = 'Gate 1 approved for the plan on this issue.'
CONFLICT = 'Issue description changed or ownership unclear. Preserve edits and reconcile the plan'


def text(value, name):
    require(isinstance(value, str), f'Gate 1 requires text for {name}')
    value = value.strip().replace('\r\n', '\n')
    plain = value.strip(' \t\n*_~`-.!?[]<>:').casefold()
    require(plain and plain not in ('tbd', 'todo', 'tba', 'fixme', 'unknown', 'n/a', 'none',
                                    'pending', 'placeholder', 'to be determined'),
            f'Gate 1 requires substantive {name}')
    require(PREFIX not in value and RECEIPT not in value, 'Reserved Auto description marker')
    return value


def entries(plan, name):
    values = plan.get(name)
    require(isinstance(values, list) and (values or name == 'questions'),
            f'Gate 1 requires a list of {name}')
    return values


def field(item, key):
    require(isinstance(item, dict), f'Gate 1 requires an object containing {key}')
    return text(item.get(key), key)


def criteria_text(plan):
    """Keep the independent review adapter's criteria a string across plan versions."""
    if isinstance(plan.get('criteria'), str):
        return field(plan, 'criteria')
    return '\n'.join(f"- [ ] {field(c, 'outcome')} — {field(c, 'test')}"
                     for c in entries(plan, 'criteria'))


def research_text(plan, routine):
    lines = ['### Key findings', '']
    for item in entries(plan, 'research'):
        finding = field(item, 'finding')
        source = field(item, 'source')
        confidence = field(item, 'confidence')
        require(confidence in ('high', 'medium', 'low'), 'Specify high, medium or low confidence')
        lines.append(f'- {finding} ({source}, {confidence} confidence)')
    if not routine or 'constraints' in plan:
        lines.extend(['', '### Constraints', '', field(plan, 'constraints')])
    questions = entries(plan, 'questions')
    if questions:
        lines.extend(['', '### Open questions and decisions', ''])
        for item in questions:
            status = field(item, 'status')
            require(status in ('resolved', 'nonblocking'), 'Resolve blocking questions before Gate 1')
            lines.append(f"- {field(item, 'question')} ({status}) {field(item, 'reason')}")
    return '\n'.join(lines)


def structured(plan):
    return isinstance(plan, dict) and (set(plan) != set(SECTIONS)
                                      or not isinstance(plan.get('research'), str))


def plan_text(scope):
    plan = scope.get('plan')
    require(isinstance(plan, dict), 'Gate 1 requires a plan')
    modern = structured(plan)
    sections = []

    def add(title, content):
        sections.append(f'## {title}\n\n{content}')

    if modern:
        allowed = set(SECTIONS) | {'depth', 'problem', 'background', 'constraints', 'alternatives',
                                   'decision', 'questions', 'steps', 'recovery'}
        require(not set(plan) - allowed, 'Unrecognized plan fields. Check the structured plan example')
        depth = plan.get('depth', 'full')
        require(depth in ('routine', 'full'), 'Unknown research depth')
        routine = depth == 'routine'
        add('Summary', field(plan, 'scope'))
        add('Problem and impact', field(plan, 'problem'))
        if not routine or 'background' in plan:
            add('Background', field(plan, 'background'))
        add('Research', research_text(plan, routine))
        add('Project tenets', field(plan, 'tenets'))
        if not routine or 'alternatives' in plan:
            add('Alternatives considered', field(plan, 'alternatives'))
        add('Decision and rationale', field(plan, 'decision'))
        steps = entries(plan, 'steps')
        add('Implementation plan', '\n'.join(f"{n}. {text(step, 'step')}"
                                              for n, step in enumerate(steps, 1)))
        require(isinstance(plan.get('criteria'), list), 'Map each acceptance criterion to a test')
        add('Acceptance criteria', criteria_text(plan))
        add('Validation', field(plan, 'tests'))
        add('Risks and recovery', field(plan, 'risks') + '\n\n' + field(plan, 'recovery'))
    else:
        # Preserve the exact rendering of six-string plans on historical tasks.
        for key in SECTIONS:
            field(plan, key)
            add('Acceptance criteria' if key == 'criteria' else key.capitalize(), plan[key])

    if scope.get('parent'):
        sections.append('Part of #' + str(scope['parent']))
        if modern:
            paths = entries(scope, 'paths')
            paths = [text(path, 'owned path') for path in paths]
            require(all(not PurePosixPath(path).is_absolute() and '..' not in PurePosixPath(path).parts
                        and '\n' not in path for path in paths), 'Use repository-relative owned paths')
            owned = ', '.join('`' + path + '`' for path in paths)
            sections.append(f"Writer {field(scope, 'writer')} owns {owned}.")
    sections.extend('Depends on #' + str(dep) for dep in scope.get('depends', []))
    body = '\n\n'.join(sections)
    if modern:
        return BEGIN + '\n' + body + '\n' + END
    return body


def digest(block):
    return hashlib.sha256(block.encode()).hexdigest()


def receipt(block):
    return RECEIPT + digest(block) + ' -->'


def split(body):
    require(body.count(PREFIX) == 2 and BEGIN in body and END in body, CONFLICT)
    before, _, tail = body.partition(BEGIN)
    inner, end, after = tail.partition(END)
    require(end, CONFLICT)
    return before, BEGIN + inner + END, after


def revised(body, decision, plan):
    """A body marker alone cannot authorize replacing any of the reporter's text."""
    if PREFIX not in body:
        require(RECEIPT not in decision, CONFLICT)
        return body + ('\n\n' if body else '') + plan
    before, old, after = split(body)
    if old == plan:  # Creation or a lost response before the receipt was recorded.
        return body
    require(decision.endswith('\n' + receipt(old)), CONFLICT)
    return before + plan + after


def completed(body, decision, pr):
    """Only attach a proved merge to the previously recorded plan, even on retry."""
    before, block, after = split(body)
    note = f"\n\n## Outcome\n\nMerged #{pr['number']} at `{pr['merge_commit_sha']}`."
    suffix = '\n' + END
    if block.endswith(note + suffix):
        require(decision.endswith('\n' + receipt(block.removesuffix(note + suffix) + suffix)), CONFLICT)
        return body
    require(block.endswith(suffix) and decision.endswith('\n' + receipt(block)), CONFLICT)
    return before + block.removesuffix(suffix) + note + suffix + after
