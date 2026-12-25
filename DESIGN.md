---
name: "모아 오피스"
description: "Mac에서 한글과 Office 문서를 열고 편집하는 로컬 웹앱"
colors:
  primary: "#2355da"
  hover: "#1744c1"
  paper: "#ffffff"
  ink: "#17233b"
  muted: "#5f6c82"
  line: "#e1e6ee"
  drop: "#f4f8ff"
  danger: "#b92e38"
typography:
  display:
    fontFamily: "Pretendard, Apple SD Gothic Neo, sans-serif"
    fontSize: "clamp(23px, 3vw, 29px)"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.036em"
  headline:
    fontFamily: "Pretendard, Apple SD Gothic Neo, sans-serif"
    fontSize: "21px"
    fontWeight: 700
  title:
    fontFamily: "Pretendard, Apple SD Gothic Neo, sans-serif"
    fontSize: "19px"
    fontWeight: 600
    letterSpacing: "-0.035em"
  body:
    fontFamily: "Pretendard, Apple SD Gothic Neo, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    letterSpacing: "-0.017em"
  label:
    fontFamily: "Pretendard, Apple SD Gothic Neo, sans-serif"
    fontSize: "13px"
    fontWeight: 400
rounded:
  control: "8px"
  open: "10px"
  dialog: "16px"
  drop: "18px"
spacing:
  control: "8px"
  group: "12px"
  section: "24px"
  gutter: "32px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.paper}"
    rounded: "{rounded.control}"
    padding: "0 14px"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "0 14px"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.paper}"
    rounded: "{rounded.control}"
    padding: "0 14px"
  search:
    height: "38px"
    rounded: "{rounded.control}"
  tab-selected:
    textColor: "{colors.ink}"
    height: "61px"
  format-hwp:
    height: "39px"
    width: "54px"
    rounded: "{rounded.control}"
  drop-zone:
    rounded: "{rounded.drop}"
    backgroundColor: "{colors.drop}"
    padding: "36px 16px 32px"
---

# 모아 오피스 디자인 기준

## Overview

**Creative North Star: "문서를 바로 열고 사본으로 보관하기"**

첫 화면에서 세 장의 문서 그림과 파일 선택 버튼을 한곳에 모은다. 그 아래에 원본 보존 안내와 최근 문서를 배치한다.

편집 화면에서는 파일명과 저장 상태를 같은 열에 두고, 나머지 높이는 문서에 할당한다. 이 기준은 앱의 공통 화면에 적용하며 내장 편집기와 문서의 서식은 각각 유지한다.

**Key Characteristics**

- 드래그와 파일 선택을 같은 영역에서 제공한다.
- 최근 문서와 내 양식을 탭으로 구분한다.
- 저장과 사본 다운로드를 따로 표시한다.

## Colors

남색은 본문과 제목, 회청색은 파일 정보와 안내, 연한 회색은 행 구분선에 쓴다. 녹색 점은 연결됨, 주황색 점은 확인 중인 상태를 나타낸다.

**The Primary Action Rule.** 주요 동작은 파란 바탕으로 강조하고, 현재 탭에는 파란 밑줄을 긋는다.

## Typography

공통 화면에는 로컬 Pretendard를 쓰고 Apple SD Gothic Neo와 기본 고딕체를 대체 글꼴로 둔다. 제목은 한국어 어절이 갈라지지 않게 한다. 긴 파일명은 한 줄로 줄이고 날짜와 크기에는 폭이 일정한 숫자를 쓴다.

## Layout

첫 화면 본문은 최대 1036px로 가운데 정렬한다. 너비 700px 이하에서는 좌우 여백을 17px로 좁히고 검색과 형식 선택을 탭 아래로 내린다. 파일 행의 시각 표시는 숨긴다. 편집 화면은 브라우저 높이를 채우고 상단 도구 모음 아래의 공간을 문서에 배정한다.

## Elevation & Depth

목록과 도구 모음은 가는 선으로 구분한다. 세 장의 종이 그림은 겹쳐진 순서가 드러나도록 작은 그림자를 쓴다. 대화상자에는 어두운 반투명 배경과 넓은 그림자를 적용한다.

## Shapes

버튼과 입력란은 모서리를 같은 크기로 둥글린다. 파일 놓기 영역은 더 둥근 모서리와 파란 점선, 옅은 파란 바탕으로 경계를 표시한다.

## Components

- **파일 놓기** 파일을 끌어오면 외곽선이 두꺼워지고 세 장의 그림이 펼쳐진다. 파일 선택 버튼은 최소 148×47px로 유지한다.
- **목록** 문서 종류는 Word에 파랑, PowerPoint에 주황, 한글에 청록을 쓰고 확장자를 함께 표시한다. 검색 결과가 없으면 필터 초기화를 제공한다.
- **편집 도구** 저장은 테두리 버튼, 사본 다운로드는 강조 버튼이다. 저장 중에는 중복 실행을 막고 오류가 나면 원본 받기와 복구 동작을 보여준다.
- **키보드 조작** 버튼과 링크는 초점이 들어오면 바깥에 파란 선을 두른다. 검색란은 테두리 색으로 초점을 표시한다.

## Do's and Don'ts

- Do 형식 표시에는 확장자를 쓰고 연결 상태에는 문구를 함께 둔다.
- Do 모바일에서 글자를 숨긴 버튼에도 한국어 접근성 이름을 유지한다.
- Don't 문서 목록의 각 행에 그림자를 추가하지 않는다.
- Don't 동작 줄이기를 선택한 사용자에게 전환이나 회전 애니메이션을 재생하지 않는다.
