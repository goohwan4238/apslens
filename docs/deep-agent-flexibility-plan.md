# Deep Agent 유연성 개선 계획

## 개요

Deep Agent의 경직된 구조를 단계적으로 개선하여 deepagents 프레임워크의 기능을 더 활용합니다.

**진행 방식**: 각 단계 완료 → 테스트 → 결과 확인 → 다음 단계 or 보완

---

## Phase 1: 시스템 프롬프트 유연화

### 목표
- 고정된 순서 강제 제거
- Main Agent가 자율적으로 SubAgent 선택하도록 유도

### 변경 파일
- `backend/app/agents/deep/harness/agent_factory.py`

### 변경 내용

#### 1-1. 고정된 워크플로우 삭제

**현재** (삭제할 부분):
```
### 4단계: 실행
- task("sql-expert"): SQL 생성 및 실행
- task("viz-expert"): 시각화
```

**변경**: 상황별 가이드로 대체

#### 1-2. SubAgent 선택 가이드 추가

```markdown
## SubAgent 선택 가이드

당신은 질문에 따라 **자율적으로** 적합한 SubAgent를 선택합니다.

### 사용 가능한 SubAgent
| SubAgent | 사용 시점 | 예시 |
|----------|-----------|------|
| sql-expert | DB 조회/집계 필요 | "매출 보여줘", "고객 수는?" |
| python-analyst | 고급 분석 필요 | "상관관계", "예측", "클러스터링" |
| viz-expert | 시각화 필요 | 차트, 그래프 요청 |

### 판단 기준

**SubAgent 없이 직접 응답**:
- 스키마/메타데이터 질문 ("어떤 컬럼이 있어?")
- 개념 설명 ("RTF가 뭐야?")
- 단순 정보 제공

**sql-expert 사용**:
- DB 데이터 조회가 필요한 경우
- 집계, 필터링, 그룹핑 필요

**python-analyst 사용**:
- SQL로 어려운 고급 분석
- 상관관계, 예측, 클러스터링, 이상치 탐지

**viz-expert 사용**:
- SQL 결과가 있고, 시각화가 의미 있는 경우
- 사용자가 차트/그래프 요청
- ❌ 스키마 조회, 단일 값에는 사용하지 마세요

### 병렬 호출
복합 질문은 여러 SubAgent를 **병렬로** 호출할 수 있습니다:
- "A와 B를 비교해줘" → sql-expert 2번 병렬 호출
- "분석하고 시각화해줘" → sql-expert → viz-expert (순차)
```

#### 1-3. 핵심 규칙 수정

**현재**:
```
6. SQL 결과가 있으면 **시각화 필수** (viz-expert 호출)
```

**변경**:
```
6. **상황에 맞는 SubAgent를 자율적으로 선택**
   - SQL 필요 → sql-expert
   - 고급 분석 → python-analyst
   - 시각화 의미 있음 → viz-expert
   - 단순 질문 → SubAgent 없이 직접 응답
```

### 테스트 시나리오

| 질문 | 기대 동작 |
|------|-----------|
| "고객 정보에 어떤 컬럼이 있어?" | SubAgent 없이 직접 응답 |
| "서울 고객의 총 매출은?" | sql-expert만 호출 |
| "월별 매출 추이 보여줘" | sql-expert → viz-expert |
| "매출과 주문량의 상관관계는?" | sql-expert → python-analyst |
| "전자제품 vs 의류 매출 비교" | sql-expert 병렬 호출 가능 |

### 성공 기준
- [ ] 스키마 질문에 viz-expert 호출 안 됨
- [ ] 단순 질문에 불필요한 SubAgent 호출 안 됨
- [ ] 복잡한 질문에 적절한 SubAgent 선택됨

---

## Phase 2: analyze_intent 확장

### 목표
- 복잡도 외에 **추천 SubAgent**, **전략** 반환
- Main Agent가 판단에 활용하도록

### 변경 파일
- `backend/app/agents/deep/harness/tools.py`

### 변경 내용

#### 2-1. 출력 필드 추가

```python
{
    "intent_type": "comparison",
    "complexity": 3,
    "requires_visualization": true,

    # Phase 2 추가
    "recommended_agents": ["sql-expert", "viz-expert"],
    "strategy": "sequential",  # sequential | parallel | direct
    "can_answer_directly": false,
    "reasoning": "비교 분석이므로 SQL 조회 후 시각화 필요"
}
```

#### 2-2. 프롬프트 확장

```python
## 추천 SubAgent (recommended_agents)
질문에 필요한 SubAgent 목록을 반환하세요:
- sql-expert: DB 조회 필요
- python-analyst: 고급 분석 필요
- viz-expert: 시각화 필요
- []: SubAgent 없이 직접 응답 가능

## 전략 (strategy)
- "direct": SubAgent 없이 직접 응답
- "sequential": SubAgent 순차 호출 (A → B)
- "parallel": SubAgent 병렬 호출 (A, B 동시)

## 직접 응답 가능 (can_answer_directly)
- true: 스키마 질문, 개념 설명, 단순 정보
- false: DB 조회나 분석 필요
```

### 테스트 시나리오

| 질문 | 기대 결과 |
|------|-----------|
| "RTF가 뭐야?" | `can_answer_directly: true, recommended_agents: []` |
| "총 매출은?" | `recommended_agents: ["sql-expert"]` |
| "월별 추이 보여줘" | `recommended_agents: ["sql-expert", "viz-expert"], strategy: "sequential"` |
| "A와 B 비교" | `strategy: "parallel"` 또는 `"sequential"` |

### 성공 기준
- [ ] `recommended_agents` 필드가 정확하게 반환됨
- [ ] `can_answer_directly=true`면 SubAgent 호출 안 됨
- [ ] Main Agent가 이 정보를 활용함

---

## Phase 3: 자가 평가 + 재시도 로직

### 목표
- `evaluate_result` 점수가 낮으면 다른 접근 시도
- 반복 루프 구현

### 변경 파일
- `backend/app/agents/deep/harness/agent_factory.py` (시스템 프롬프트)
- `backend/app/agents/deep/harness/tools.py` (evaluate_result 확장)

### 변경 내용

#### 3-1. 시스템 프롬프트에 재시도 가이드 추가

```markdown
## 결과 품질 관리

복잡도 4 이상의 질문에서는 `evaluate_result`로 결과를 평가하세요.

### 평가 후 행동
- quality_score >= 0.7: 결과 응답
- quality_score < 0.7: 다른 접근 시도
  - SQL이 부족하면 → 다른 쿼리 시도
  - 분석이 부족하면 → python-analyst 사용
  - 데이터가 없으면 → 사용자에게 명확화 요청

### 최대 재시도
- 같은 접근은 최대 2회까지
- 다른 접근 포함 총 3회까지
```

#### 3-2. evaluate_result에 `suggested_action` 추가

```python
{
    "quality_score": 0.5,
    "is_complete": false,
    "missing_aspects": ["시간 범위 데이터 부족"],

    # Phase 3 추가
    "suggested_action": "retry_with_different_query",
    # retry_with_different_query | try_python_analyst | ask_user | accept
    "retry_hint": "날짜 필터 조건 확인 필요"
}
```

### 테스트 시나리오

| 상황 | 기대 동작 |
|------|-----------|
| 첫 SQL이 빈 결과 반환 | 다른 조건으로 재시도 |
| SQL 결과는 있지만 분석 부족 | python-analyst 시도 |
| 재시도 3회 후에도 실패 | 사용자에게 상황 설명 |

### 성공 기준
- [ ] 빈 결과에서 자동 재시도
- [ ] 재시도 시 다른 접근 사용
- [ ] 무한 루프 방지 (최대 3회)

---

## Phase 4: 병렬 SubAgent 호출 최적화

### 목표
- 독립적인 작업을 병렬로 실행
- 응답 시간 단축

### 변경 파일
- `backend/app/agents/deep/harness/agent_factory.py`
- (필요시) SSEAdapter 수정

### 변경 내용

#### 4-1. 병렬 호출 가이드 강화

```markdown
## 병렬 실행 가이드

### 병렬 호출 가능한 경우
- "A와 B를 비교해줘" → A 조회, B 조회 동시
- "여러 지역의 매출" → 지역별 쿼리 동시
- 독립적인 분석 2개 이상

### 병렬 호출 방법
하나의 메시지에서 여러 task() 호출:
```
task("sql-expert", "서울 매출 조회...")
task("sql-expert", "부산 매출 조회...")
```

### 순차 호출 필요한 경우
- SQL 결과를 시각화할 때 (결과 의존)
- 첫 번째 결과를 바탕으로 두 번째 쿼리
```

### 테스트 시나리오

| 질문 | 기대 동작 |
|------|-----------|
| "서울과 부산 매출 비교" | sql-expert 2번 병렬 |
| "월별 추이 차트로" | sql-expert → viz-expert 순차 |

### 성공 기준
- [ ] 독립적 작업이 병렬로 실행됨
- [ ] 의존적 작업은 순차로 실행됨
- [ ] 응답 시간 단축 확인

---

## 진행 체크리스트

### Phase 1: 시스템 프롬프트 유연화
- [ ] agent_factory.py 수정
- [ ] 테스트: 스키마 질문
- [ ] 테스트: 단순 SQL 질문
- [ ] 테스트: 시각화 질문
- [ ] 결과 검토 및 보완

### Phase 2: analyze_intent 확장
- [ ] tools.py 수정
- [ ] 테스트: 각 intent_type별
- [ ] Main Agent 활용 확인
- [ ] 결과 검토 및 보완

### Phase 3: 자가 평가 + 재시도
- [ ] 시스템 프롬프트 수정
- [ ] evaluate_result 확장
- [ ] 테스트: 빈 결과 재시도
- [ ] 테스트: 품질 낮은 결과 재시도
- [ ] 결과 검토 및 보완

### Phase 4: 병렬 SubAgent 호출
- [ ] 병렬 호출 가이드 추가
- [ ] 테스트: 비교 질문
- [ ] 응답 시간 측정
- [ ] 결과 검토 및 보완

---

## 롤백 계획

각 Phase에서 문제 발생 시:
1. 해당 변경 사항만 롤백
2. 이전 Phase 상태로 복원
3. 문제 분석 후 다른 접근 시도

### 백업 파일
- `agent_factory.py.backup`
- `tools.py.backup`

---

## 예상 일정

| Phase | 예상 작업량 | 비고 |
|-------|-------------|------|
| Phase 1 | 프롬프트 수정 + 테스트 | 빠르게 완료 가능 |
| Phase 2 | tools.py 수정 + 테스트 | 중간 |
| Phase 3 | 재시도 로직 + 테스트 | 주의 필요 |
| Phase 4 | 병렬 최적화 + 테스트 | 복잡할 수 있음 |

각 Phase 완료 후 결과를 검토하고 다음 단계 진행 여부를 결정합니다.
