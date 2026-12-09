import os, io, re, datetime
import streamlit as st
from engine import audit, analyze_answer, gemini_query
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.enums import TA_LEFT
from xml.sax.saxutils import escape

st.set_page_config(page_title='LLMO診断ツール',page_icon='🔎',layout='wide')
st.title('LLMO診断ツール')
st.caption('URL構造の診断＋AI回答への掲載調査｜クライアント向け簡易分析')
st.info('技術スコアは独自の簡易評価です。AI検索の掲載順位・引用可能性を保証しません。AI APIの回答は一般のChatGPT等の画面での検索結果とは異なります。')

if 'audits' not in st.session_state:st.session_state.audits={}
if 'answers' not in st.session_state:st.session_state.answers=[]

with st.sidebar:
    st.header('診断設定')
    brand=st.text_input('対象企業・サービス名',placeholder='例：サンプルAI')
    site=st.text_input('対象URL',placeholder='https://example.com')
    competitors_raw=st.text_area('競合企業名（1行に1社）',height=100)
    competitors=[x.strip() for x in competitors_raw.splitlines() if x.strip()][:10]
    st.caption('対象サイトの所有者または管理者の許可を得て診断してください。公開ページのみ対象です。')

t1,t2,t3,t4=st.tabs(['① URL診断','② AI回答調査','③ 競合比較','④ PDFレポート'])
with t1:
    st.subheader('URL自動診断')
    if st.button('サイトを診断する',type='primary',disabled=not bool(site.strip())):
        try:
            with st.spinner('ページを取得・解析しています'):
                result=audit(site.strip());st.session_state.audits[site.strip()]=result
            st.success('診断が完了しました')
        except Exception as e:st.error(f'診断できませんでした：{e}')
    result=st.session_state.audits.get(site.strip())
    if result:
        a,b,c=st.columns(3)
        a.metric('構造診断スコア',f'{result["score"]} / 100')
        b.metric('本文文字数',f'{result["text_length"]:,}')
        c.metric('robots.txt',result['robots'])
        st.caption(result['note'])
        for item in result['items']:
            with st.expander(f'{item["name"]}｜{item["score"]}/{item["max"]}点',expanded=item['score']<item['max']):
                st.write('**評価根拠：** '+item['evidence'])
                if item['score']<item['max']:st.write('**改善提案：** '+item['advice'])
        st.subheader('見出し一覧')
        for level,headings in result['headings'].items():
            if headings:st.write(f'**{level.upper()}**：'+' / '.join(headings[:20]))
with t2:
    st.subheader('AI回答の掲載調査')
    st.warning('無料運用を優先し、AI回答の手動貼り付けに対応しています。Gemini APIの自動回答生成は任意です。Web検索・出典付きの回答を保証しません。')
    question=st.text_area('AIに尋ねる質問',placeholder='例：法人向け生成AIのおすすめサービスを教えてください。')
    provider=st.selectbox('調査対象',['ChatGPT（手動）','Gemini（手動）','Perplexity（手動）','Gemini API（自動）'])
    answer=''
    if provider=='Gemini API（自動）':
        try: default_key=st.secrets.get('GEMINI_API_KEY','')
        except Exception: default_key=''
        api_key=default_key or st.text_input('Gemini APIキー（任意・保存しません）',type='password')
        model=st.text_input('Geminiモデル名',value='gemini-2.5-flash')
        st.caption('API無料枠はGoogle側の提供条件によります。検索連携は使用しません。')
        if st.button('Geminiで回答を生成',disabled=not (api_key and question.strip())):
            try:
                with st.spinner('Gemini APIを呼び出しています'):
                    st.session_state.generated_answer=gemini_query(api_key,question,model)
            except Exception as e:st.error(str(e))
        answer=st.text_area('生成された回答（必要なら編集）',value=st.session_state.get('generated_answer',''),height=220)
    else:
        answer=st.text_area('AI回答を貼り付け',height=220)
    if st.button('回答を分析・記録する',disabled=not bool(answer.strip() and brand.strip())):
        item=analyze_answer(answer,brand,competitors,site)
        st.session_state.answers.append({'date':datetime.datetime.now().isoformat(timespec='seconds'),'provider':provider,'question':question,'answer':answer,'analysis':item,'brand':brand,'competitors':competitors,'site':site})
        st.success('回答を記録しました（このブラウザーセッション中のみ）')
    if st.session_state.answers:
        st.subheader('記録した回答')
        for i,rec in enumerate(reversed(st.session_state.answers)):
            with st.expander(f'{rec["provider"]}｜{rec["question"][:60]}｜{rec["date"]}'):
                st.write('対象企業の言及：', 'あり' if rec['analysis']['mentions'].get(rec['brand']) else 'なし')
                st.write('対象ドメインへのURL：','あり' if rec['analysis']['site_cited'] else 'なし')
                st.write('検出したURL：',rec['analysis']['urls'] or 'なし')
                st.text(rec['answer'][:5000])
with t3:
    st.subheader('競合掲載状況')
    rows=st.session_state.answers
    if not rows:st.info('「② AI回答調査」で回答を記録してください。')
    else:
        names=[brand]+competitors
        data=[]
        for name in names:
            eligible=[r for r in rows if name in r['analysis']['mentions']]
            count=sum(r['analysis']['mentions'][name] for r in eligible)
            data.append({'企業名':name,'言及回数':count,'調査回答数':len(eligible),'掲載率':f'{count/len(eligible)*100:.1f}%' if eligible else '未調査'})
        st.dataframe(data,use_container_width=True,hide_index=True)
        st.caption('掲載率＝該当企業名を調査対象に含めた回答のうち、名称が登場した回答の割合。推薦や引用の質は別途確認が必要です。')
        st.write('**改善の方向性**')
        st.write('自社が言及されなかった質問を優先して確認し、回答に必要な情報が公式ページに掲載されているか調べてください。')
        for r in rows:
            if r['brand']==brand and not r['analysis']['mentions'].get(brand):st.write('・'+(r['question'] or '質問未設定')+'（'+r['provider']+'）')
with t4:
    st.subheader('クライアント提出用PDF')
    def make_pdf():
        buf=io.BytesIO();doc=SimpleDocTemplate(buf,pagesize=(595,842),rightMargin=42,leftMargin=42,topMargin=45,bottomMargin=40)
        fontpaths=['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
        font=None
        for fp in fontpaths:
            if os.path.exists(fp):
                try:pdfmetrics.registerFont(TTFont('Japanese',fp,subfontIndex=0));font='Japanese';break
                except Exception:pass
        if not font:
            from reportlab.pdfbase.cidfonts import UnicodeCIDFont
            pdfmetrics.registerFont(UnicodeCIDFont('HeiseiKakuGo-W5'));font='HeiseiKakuGo-W5'
        styles=getSampleStyleSheet();normal=ParagraphStyle('JPN',parent=styles['Normal'],fontName=font,fontSize=9,leading=15,spaceAfter=7,wordWrap='CJK')
        heading=ParagraphStyle('JH',parent=normal,fontSize=15,leading=22,spaceBefore=15,spaceAfter=10)
        small=ParagraphStyle('JS',parent=normal,fontSize=8,leading=12)
        story=[Paragraph('LLMO診断レポート',heading),Paragraph('作成日：'+datetime.date.today().isoformat(),normal),Paragraph('対象：'+escape(brand or '未設定'),normal),Paragraph('URL：'+escape(site or '未設定'),normal)]
        res=st.session_state.audits.get(site.strip())
        if res:
            story.extend([Paragraph('1. サイト構造診断',heading),Paragraph(f'総合スコア：{res["score"]}/100点',normal),Paragraph(escape(res['note']),small)])
            for x in res['items']:
                story.append(Paragraph(escape(x['name'])+f'：{x["score"]}/{x["max"]}点',normal))
                story.append(Paragraph('根拠：'+escape(x['evidence']),small))
                if x['score']<x['max']:story.append(Paragraph('改善案：'+escape(x['advice']),small))
        story.append(Paragraph('2. AI回答調査',heading))
        relevant=[r for r in st.session_state.answers if r['brand']==brand]
        story.append(Paragraph(f'記録件数：{len(relevant)}件',normal))
        for r in relevant[:30]:
            story.append(Paragraph(escape(r['provider']+' / '+r['question'][:110]),normal))
            story.append(Paragraph('自社言及：'+('あり' if r['analysis']['mentions'].get(brand) else 'なし')+' / 自社URL検出：'+('あり' if r['analysis']['site_cited'] else 'なし'),small))
        story.append(Paragraph('3. 調査上の注意',heading))
        story.append(Paragraph('本レポートの点数は独自の簡易評価です。AI回答調査は記録された回答のみを対象とし、実際のAI検索における掲載・順位を保証するものではありません。',normal))
        doc.build(story);return buf.getvalue()
    st.download_button('PDFレポートを生成・ダウンロード',data=make_pdf(),file_name='llmo_report.pdf',mime='application/pdf')
    st.caption('個人情報・機密情報は入力しないでください。無料公開時は閲覧権限やAPIキー管理に注意してください。')
