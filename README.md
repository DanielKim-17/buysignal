# 통합 매매 신호

Yahoo Finance의 최근 2년 일봉으로 13개 상품의 SignalView와 TradeNow 매수 전략을 비교하는 Streamlit 앱입니다. 주문을 전송하지 않습니다.

## GitHub와 Streamlit Community Cloud

1. GitHub에 빈 저장소를 만듭니다. 저장소가 공개되면 계산식과 상품별 설정도 공개되므로 비공개 저장소를 권장합니다.
2. 이 폴더의 **내용**을 저장소 루트에 올립니다. ZIP을 사용할 때는 먼저 압축을 풉니다. 루트에 app.py, requirements.txt, strategies.json, engine 폴더가 보여야 합니다. engine 안의 파일명과 대소문자를 유지하세요.
3. [Streamlit Community Cloud](https://share.streamlit.io/)에서 GitHub 저장소를 연결하고 새 앱을 만듭니다. 저장소와 업로드한 브랜치를 선택하고 Main file path에 `app.py`를 입력합니다. Python은 3.12를 권장합니다. DB 연결이나 Secrets 입력은 필요하지 않습니다.
4. 배포 후 앱의 공유 범위와 접근 권한을 확인합니다. Summary의 13개 상품, 일봉 날짜, 상품 선택과 상세조건을 확인합니다.

## 로컬 실행

이 폴더에서 다음 명령을 실행합니다.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

인터넷 없이 화면과 계절성 입력을 검증하려면 패키지 설치 후 `python smoke_test.py`를 실행합니다. 테스트에서만 합성 일봉을 사용합니다.

## 사용 시 확인할 내용

- 요약표에서 ★ 표시된 전략만 투표합니다. 최종 신호는 목표 보유 상태입니다. 주황색 ◆는 현재 종가가 보유 중인 투표 전략의 기준가보다 낮다는 표시입니다.
- 왼쪽 설정을 펼쳐 옥수수·대두의 체결 월과 과거 10년 해당 월 평균 수익률을 입력하고 조회를 누릅니다. 입력은 브라우저 세션에서만 유지됩니다.
- 최근 일봉은 장중에 변할 수 있습니다. 조회 시각과 실제 일봉 날짜를 확인하세요. Yahoo 응답 지연이나 요청 제한이 생기면 자동 갱신을 끄고 잠시 뒤 다시 조회하세요. 다른 시세나 합성값으로 자동 대체하지 않습니다.
- engine에는 신호 계산 함수가, strategies.json에는 매수 전략 설정이 들어 있습니다. 로컬 Excel 및 DB와 자동 동기화되지 않습니다. 원본을 변경하면 배포본을 다시 생성하고 검증한 후 변경 파일을 GitHub에 반영하세요.
