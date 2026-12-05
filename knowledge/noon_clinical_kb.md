# 昼用X投稿 臨床知見ナレッジベース（運動器領域メイン）

NotebookLM の一次文献・ガイドライン等から抽出した、経験年数を問わず理学療法士が明日の臨床で使える臨床知見（※投稿文に経験年数表記・指示口調は使わない）（URL・宣伝なし、X単体完結用）。
- GitHub Actions 上で `nlm` CLI の認証が利用できない場合のフォールバック知識ベースとして使用されます。
- Mac ローカルで `python3 scripts/export_nlm_knowledge.py` を実行すると、NotebookLM のノートブックから抽出した知見を `knowledge/nlm_exported_kb.md` に同期し、自動的に候補へ追加できます。
- 既存の `past_articles.md` および `note-themes.txt` と重複するテーマは選定時に自動で除外されます。

---

## [kb-ankle-cai-wblt] 足関節捻挫後の背屈制限と荷重位背屈テスト（WBLT）
- source_id: kb-ankle-cai-wblt
- origin: knowledge_base
- domain: 運動器・足関節
- topic: 足関節外側靭帯損傷後の背屈制限とWBLT評価
- keywords: 足関節捻挫, 慢性足関節不安定症, CAI, 背屈制限, WBLT, 距骨後方滑走
- reference: Martin et al., JOSPT CPG 2021 (Ankle Stability and Movement Coordination Impairments)
- summary: 足関節外側靭帯損傷後は疼痛が引いても背屈可動域制限（距骨後方滑走不全）が残存しやすく、慢性足関節不安定症（CAI）や再捻挫の危険因子となる。非荷重位ゴニオメーターだけでなく、壁を使った荷重位背屈テスト（WBLT：壁〜母趾先端の距離・脛骨前傾角度）で左右差を確認し、距骨モビライゼーションとバランス訓練を組み合わせることが推奨される。
- post: |
  足関節捻挫で痛みが引いたのに再捻挫を繰り返すケース、見落としはだいたい1つです。

  ・非荷重ROMは正常に見える
  ・荷重位で距骨の後方滑走が詰まる
  ・壁テスト（WBLT）の左右差が残存

  見極めの手順と介入の組み立ては図解にまとめました。

## [kb-frozen-shoulder-irritability] 凍結肩の病期・刺激性（Irritability）に応じた負荷調整
- source_id: kb-frozen-shoulder-irritability
- origin: knowledge_base
- domain: 運動器・肩関節
- topic: 凍結肩の刺激性（Irritability）分類に基づくROM負荷調整
- keywords: 凍結肩, 肩関節周囲炎, 夜間痛, Irritability, 高刺激性, JOSPT
- reference: Kelley et al., JOSPT CPG 2013 (Shoulder Pain and Mobility Deficits: Adhesive Capsulitis)
- summary: 凍結肩の理学療法では「とにかく伸ばす」のではなく、疼痛の刺激性（High / Moderate / Low Irritability）で強度を切り分けることが重要。安静時痛・夜間痛が強く容易に痛みが誘発される高刺激期は、強引な終末域ストレッチを避け、無痛域での愛護的な自動・他動運動と患者教育・疼痛管理を優先する。
- post: |
  凍結肩で「頑張って伸ばすほど夜間痛が悪化する」ケース、負荷段階のズレが原因です。

  ・高刺激期：終末域ストレッチは逆効果
  ・見るべき指標：夜間痛と動かした後の痛み持続
  ・優先順位：無痛域の愛護的運動＋教育

  刺激性別の負荷切り分けは図解に整理しました。

## [kb-rcrsp-ssmp] 腱板関連肩痛（RCRSP）におけるインピンジメント徴候の限界と症状修正
- source_id: kb-rcrsp-ssmp
- origin: knowledge_base
- domain: 運動器・肩関節
- topic: 腱板関連肩痛の症状修正手技（SSMP）による負荷応答評価
- keywords: 腱板関連肩痛, RCRSP, 肩峰下インピンジメント, Neer, Hawkins, SSMP
- reference: Lewis, Br J Sports Med 2016 (Rotator cuff related shoulder pain)
- summary: NeerテストやHawkins-Kennedyテストなどのインピンジメント徴候は感度は比較的高いが特異度が低く、単独で特定の組織損傷を断定できない。痛みの誘発だけでなく、胸椎伸展・肩甲骨アシスト・上腕骨頭制御などを加えた際に挙上時痛が即時軽減するかを確認する「症状修正（SSMP）」が介入方針決定に有用。
- post: |
  Neer・Hawkins陽性でも、実は構造損傷を単独で特定できません。

  ・誘発テストは特異度が低め
  ・痛みを出す検査だけで終わらせない
  ・胸椎伸展や肩甲骨アシストで即時軽減を確認

  「症状修正（SSMP）」の3ステップは図解にまとめました。

## [kb-pfps-hip-knee] 膝蓋大腿関節痛（PFPS）に対する股関節＋膝関節の併用強化
- source_id: kb-pfps-hip-knee
- origin: knowledge_base
- domain: 運動器・膝関節
- topic: 膝蓋大腿関節痛における股関節外転・外旋筋強化の併用効果
- keywords: 膝蓋大腿関節痛, PFPS, ニーイン, 股関節外転筋, ステップダウン, JOSPT
- reference: Willy et al., JOSPT CPG 2019 (Patellofemoral Pain)
- summary: 膝蓋大腿関節痛（PFPS）に対する運動療法では、大腿四頭筋単独の強化よりも、股関節外転・外旋筋群と膝周囲筋を組み合わせた強化プログラムの方が、早期の疼痛軽減および機能改善に優れることがJOSPTガイドラインで強く推奨されている。ステップダウンテストでの動的膝外反（ニーイン）観察と組み合わせて評価する。
- post: |
  膝前面痛（PFPS）で大腿四頭筋トレを続けても変化が乏しい時、抜けやすいのが股関節です。

  ・膝単独より「股外転・外旋＋膝」が早期改善
  ・ステップダウンで動的ニーインを確認
  ・荷重下のアライメント制御を併用

  併用の整理は図解にまとめました。

## [kb-achilles-insertional-vs-midportion] アキレス腱障害（付着部 vs 中腹部）の負荷設計の違い
- source_id: kb-achilles-insertional-vs-midportion
- origin: knowledge_base
- domain: 運動器・足部
- topic: 付着部アキレス腱障害で背屈位ヒールドロップを避ける理由
- keywords: アキレス腱障害, 付着部腱障害, 中腹部腱障害, ヒールドロップ, 圧迫ストレス, HSR
- reference: Martin et al., JOSPT CPG 2018 (Achilles Pain, Stiffness, and Muscle Power Deficits)
- summary: アキレス腱障害は中腹部（踵骨付着部から2〜6cm上）と付着部で負荷戦略が異なる。付着部アキレス腱障害では過度な足関節背屈位（段差でのヒールドロップ等）で踵骨後上縁による腱への圧迫ストレスが増大し症状を悪化させやすいため、まずは平坦面でのカーフレイズなど背屈を制限した段階的負荷から開始する。
- post: |
  アキレス腱障害でヒールドロップを処方したら悪化したケース、圧痛部位の違いが原因です。

  ・付着部タイプ：背屈位で踵骨の圧迫ストレス増大
  ・中腹部タイプ：2〜6cm上の圧痛が目安
  ・付着部はまず平坦面での段階的負荷から

  2タイプの違いは図解で対比しました。

## [kb-plantar-heel-windlass] 足底腱膜炎（足底踵部痛）に対するWindlass高負荷トレーニング
- source_id: kb-plantar-heel-windlass
- origin: knowledge_base
- domain: 運動器・足部
- topic: 足底踵部痛のWindlass機構を活用した高負荷筋力トレーニング
- keywords: 足底腱膜炎, 足底踵部痛, Windlass機構, Rathleff, カーフレイズ, 朝一歩目
- reference: Rathleff et al., Scand J Med Sci Sports 2015; Koc et al., JOSPT CPG 2023
- summary: 足底踵部痛（足底腱膜炎）に対するRCT（Rathleffら）では、足底腱膜ストレッチ単独群に比べ、丸めたタオルを足趾下に敷いて母趾伸展位（Windlass機構）でゆっくり行う高負荷カーフレイズ群が3か月時点で有意に優れた機能改善を示した。負荷適正は実施中〜翌朝の「朝一歩目の痛み」悪化の有無でモニタリングする。
- post: |
  足底腱膜炎でストレッチだけでは伸び悩む時、切り札になるのが高負荷トレです。

  ・足趾下にタオルを敷き母趾伸展位（Windlass）
  ・ゆっくり行うカーフレイズが3か月で優位
  ・負荷の適正は「翌朝一歩目の痛み」で判定

  実践の型と負荷管理は図解にまとめました。

## [kb-lateral-epicondylalgia-pfg] 外側上顆炎の指標としてのPain-Free Grip（無痛握力）
- source_id: kb-lateral-epicondylalgia-pfg
- origin: knowledge_base
- domain: 運動器・肘関節
- topic: 外側上顆炎におけるPain-Free Grip（無痛握力）と負荷管理
- keywords: 外側上顆炎, テニス肘, 無痛握力, Pain-Free Grip, 肘伸展位, 負荷管理
- reference: Coombes et al., JOSPT 2015 (Management of Lateral Elbow Tendinopathy)
- summary: 外側上顆炎（外側肘腱障害）の評価では最大握力よりも、肘伸展位・前腕回内位で「痛みが出る直前で止める無痛握力（Pain-Free Grip）」の方が臨床変化への反応性が高い。また強いストレッチやマッサージで痛みを煽るより、無痛〜軽度疼痛範囲での等尺性・段階的伸筋負荷と把持動作修正が有効。
- post: |
  外側上顆炎の再評価で「最大握力」を測っても、実は臨床変化を取りこぼしやすいです。

  ・肘伸展位・前腕回内位で痛み直前の無痛握力
  ・強い揉みほぐしは炎症を煽りやすい
  ・無痛域の等尺性〜段階的伸筋負荷へ

  評価と負荷の切り分けは図解にまとめました。

## [kb-acl-rts-criteria] ACL再建術後のスポーツ復帰（RTS）判断基準
- source_id: kb-acl-rts-criteria
- origin: knowledge_base
- domain: 運動器・膝関節
- topic: ACL再建術後の期間依存からの脱却と多面的RTS基準
- keywords: ACL再建術, スポーツ復帰, RTS, LSI, ホップテスト, ACL-RSI
- reference: Grindem et al., Br J Sports Med 2016; Webster & Feller, Am J Sports Med 2018
- summary: ACL再建術後の再断裂予防において「術後6か月だから復帰」という期間のみの判断はリスクが高い。術後9か月以降の復帰に加え、大腿四頭筋筋力LSI≧90%、ホップテストバッテリーLSI≧90%の達成により再損傷リスクが大きく低下すると報告されている。さらに心理的準備度（ACL-RSI）の評価も欠かせない。
- post: |
  ACL再建後の「術後6か月だから復帰」、実は再断裂リスクが跳ね上がる落とし穴です。

  ・時期の目安：術後9か月以降
  ・筋力＆ホップテスト：LSI 90%以上
  ・心理的準備度（ACL-RSI）も必ず確認

  復帰判断の基準値と3軸は図解に整理しました。

## [kb-hamstring-strain-askling] ハムストリングス肉離れの評価（Askling H-test）と遠心性負荷
- source_id: kb-hamstring-strain-askling
- origin: knowledge_base
- domain: 運動器・大腿
- topic: ハムストリングス肉離れのAskling H-testと再発予防
- keywords: ハムストリングス, 肉離れ, Askling H-test, ノルディックハムストリングス, 遠心性収縮, 再発予防
- reference: Askling et al., Br J Sports Med 2010; van Dyk et al., Br J Sports Med 2019
- summary: ハムストリングス肉離れは再発率が非常に高く、通常の徒手筋力や静的ストレッチ痛が消失しても高速伸張時の不安感が残存することがある。背臥位で素早く最大股関節屈曲を行うAskling H-testでの「不安感（insecurity）」の有無確認が復帰前評価に有用であり、遠心性負荷（ノルディック等）の導入が再発率低減に寄与する。
- post: |
  ハムストリングス肉離れ、圧痛もストレッチ痛も消えたのに全力走で再発する理由。

  ・静的テストでは高速伸張の不安感が隠れる
  ・背臥位で素早く脚を振るAskling H-test
  ・ノルディック等の遠心性負荷で再発予防

  復帰前チェックの全体像は図解にまとめました。

## [kb-gtps-leap-compression] 外側股関節痛（大転子部痛症候群：GTPS）の圧迫回避と負荷管理
- source_id: kb-gtps-leap-compression
- origin: knowledge_base
- domain: 運動器・股関節
- topic: 大転子部痛症候群（GTPS）におけるITBストレッチ禁忌と教育＋運動
- keywords: 大転子部痛症候群, GTPS, 中殿筋腱障害, 腸脛靭帯, 圧迫ストレス, LEAP試験
- reference: Mellor et al., BMJ 2018 (LEAP trial: Education plus exercise vs corticosteroid injection)
- summary: 大転子周囲の外側股関節痛（GTPS：中殿筋・小殿筋腱障害が主因）では、股関節内転位（脚組み、片脚立ちでの骨盤下制、患側を下にした側臥位、腸脛靭帯の強いストレッチ）が腱への圧迫ストレスを増大させる。LEAP試験では、圧迫回避の生活指導と段階的運動療法が注射や経過観察より長期成績に優れることが示された。
- post: |
  外側股関節痛（GTPS）に腸脛靭帯ストレッチを入れたら長引いたケース、圧迫ストレスが原因です。

  ・内転位（脚組み・患側下の横向き寝）がNG
  ・強いITBストレッチは腱への圧迫を増悪
  ・生活修正＋段階的な股外転筋負荷（LEAP試験）

  NG行動とOK行動の対比は図解にまとめました。

## [kb-drf-forearm-crps] 橈骨遠位端骨折術後に見落としやすい前腕回外とCRPS早期徴候
- source_id: kb-drf-forearm-crps
- origin: knowledge_base
- domain: 運動器・手関節
- topic: 橈骨遠位端骨折術後の前腕回外・手指屈曲とCRPS早期評価
- keywords: 橈骨遠位端骨折, 掌側ロッキングプレート, 前腕回外, 手指浮腫, CRPS, Budapest基準
- reference: Quadlbauer et al., Arch Orthop Trauma Surg 2017; Harden et al., Pain Med 2010 (Budapest criteria)
- summary: 橈骨遠位端骨折術後は手関節背屈ROMばかり注目されがちだが、ADL（洗顔・茶碗保持・更衣）には前腕回外可動域と手指の完全屈曲（浮腫管理・腱滑走）が直結する。また、損傷に見合わない疼痛・左右差のある皮膚温や色調変化・発汗異常・浮腫などCRPS徴候（Budapest基準）の早期把握と医師共有が極めて重要。
- post: |
  手首の背屈は出たのに患者さんの満足度が低いケース、見落としはだいたい2つです。

  ・洗顔や茶碗保持に直結する「前腕回外」
  ・浮腫と腱滑走で決まる「手指の完全屈曲」
  ・毎回確認したいCRPS初期徴候（皮膚温・色調差）

  3つのチェック軸は図解にまとめました。

## [kb-proximal-humerus-pendulum] 上腕骨近位端骨折保存療法での振り子運動（Codman体操）の落とし穴
- source_id: kb-proximal-humerus-pendulum
- origin: knowledge_base
- domain: 運動器・肩関節
- topic: 上腕骨近位端骨折保存療法での振り子運動の代償と遠位関節管理
- keywords: 上腕骨近位端骨折, 振り子運動, Codman体操, 三角筋代償, 肘拘縮, 保存療法
- reference: Long et al., J Shoulder Elbow Surg 2010 (EMG analysis of pendulum exercises)
- summary: 上腕骨近位端骨折の保存療法初期に行われる振り子運動（Codman体操）は、体幹の揺れで受動的に腕を揺らすことが目的だが、患者が腕の筋力で大きく振り回すと三角筋・棘上筋の筋活動が過剰になり疼痛や転位リスクを高める。小さな振幅での脱力確認と、三角巾固定による肘伸展制限・手部浮腫の予防が不可欠。
- post: |
  上腕骨近位端骨折の振り子運動、腕を大きく振れている人ほど実はNGなことが多いです。

  ・大振幅は三角筋・棘上筋の筋活動が過剰に
  ・体幹の揺れで「脱力・小振幅」が正解
  ・固定中に硬くなる肘伸展・手部浮腫も同時管理

  代償の見抜き方は図解で整理しました。

## [kb-degenerative-meniscus-fidelity] 変性半月板断裂に対する保存的運動療法の有効性
- source_id: kb-degenerative-meniscus-fidelity
- origin: knowledge_base
- domain: 運動器・膝関節
- topic: 変性半月板断裂（ロッキングなし）における運動療法の位置づけ
- keywords: 半月板損傷, 変性断裂, FIDELITY試験, 関節鏡視下切除, 保存療法, 神経筋トレーニング
- reference: Sihvonen et al., N Engl J Med 2013 / Ann Rheum Dis 2020 (FIDELITY trial); Kise et al., BMJ 2016
- summary: 真のメカニカルロッキングを伴わない中高年の変性半月板断裂では、関節鏡視下半月板部分切除術はシャム手術や監視下運動療法と比較して、疼痛・膝機能の長期成績で明確な優位性が示されていない（FIDELITY試験、KiseらBMJ）。患者の不安を和らげ、下肢アライメント制御と神経筋・筋力トレーニングを段階的に行うことが第一選択となる。
- post: |
  「半月板が切れているから手術しかない」と不安を抱える中高年の方、実は前提が違います。

  ・ロッキングなしの変性断裂は保存が第一選択
  ・複数RCTで運動療法と切除術の長期成績に大差なし
  ・荷重下の膝制御＋段階的筋力強化が核

  説明と介入の整理は図解にまとめました。

## [kb-nslbp-startback-stratified] 非特異的腰痛の層別化（STarT Back）と恐怖回避への対応
- source_id: kb-nslbp-startback-stratified
- origin: knowledge_base
- domain: 運動器・腰部
- topic: 非特異的腰痛のSTarT Back層別化と活動維持指導
- keywords: 非特異的腰痛, STarT Back, 恐怖回避思考, 画像所見不一致, 層別化ケア, 活動維持
- reference: Hill et al., Lancet 2011 (STarT Back trial); Brinjikji et al., AJNR 2015
- summary: 無症状者でもMRI上の椎間板膨隆や変性は加齢とともに高頻度に見られるため、画像所見だけで腰痛の原因を断定しない姿勢が重要。またSTarT Back等のツールで心理社会的因子（恐怖回避・破局的思考）が高いハイリスク群を早期に見極め、過度の安静指導を避けて可能な範囲の活動維持と段階的曝露を支援することが慢性化予防に有効。
- post: |
  「MRIで椎間板が傷んでいるから動けない」という腰痛の訴え、そのままにすると慢性化します。

  ・無症状でも加齢性の椎間板変性は高頻度
  ・STarT Backで恐怖回避リスクを早期に把握
  ・過度な安静を避け、動ける範囲の活動維持へ

  層別化と対応の分岐は図解にまとめました。

## [kb-lumbar-radiculopathy-slr] 腰椎神経根症におけるSLRとCrossed SLRの解釈の違い
- source_id: kb-lumbar-radiculopathy-slr
- origin: knowledge_base
- domain: 運動器・腰部
- topic: 腰椎椎間板ヘルニア評価におけるSLRとCrossed SLRの感度・特異度
- keywords: 腰椎椎間板ヘルニア, 神経根症, SLR, Crossed SLR, 感度, 特異度
- reference: Devillé et al., Spine 2000; van der Windt et al., Cochrane Database Syst Rev 2010
- summary: 腰椎椎間板ヘルニアによる神経根障害の理学所見では、SLR（下肢伸展挙上テスト）は感度が比較的高く除外に役立つ一方、特異度は低め（ハムストリングス張力や腰痛でも陽性化）。対して健側挙上で患側下肢痛が再現されるCrossed SLRは感度は低いが特異度が非常に高く、陽性時は椎間板ヘルニアによる神経根圧迫を強く示唆する。
- post: |
  SLR陽性＝椎間板ヘルニア確定、とは言い切れません。役割が真逆の2検査があります。

  ・SLR：感度が高く除外向き（特異度は低め）
  ・Crossed SLR：特異度が非常に高く確定寄り
  ・筋力・感覚・反射と統合して神経根高位を絞る

  2つの使い分けは図解にまとめました。

## [kb-cervical-radiculopathy-wainner] 頚椎神経根症の評価クラスター（Wainnerクラスター）
- source_id: kb-cervical-radiculopathy-wainner
- origin: knowledge_base
- domain: 運動器・頚部
- topic: 頚椎神経根症におけるWainnerの4項目テストクラスター活用
- keywords: 頚椎神経根症, Wainnerクラスター, Spurlingテスト, ULTT-A, 頚椎牽引テスト, 頚椎回旋
- reference: Wainner et al., Spine 2003 (Reliability and diagnostic accuracy of the clinical examination for cervical radiculopathy)
- summary: 頚椎神経根症は単一の整形外科的テストでは診断精度に限界がある。Wainnerらの4項目クラスター（①ULTT-A陽性、②患側頚椎回旋<60°、③牽引テストで症状軽減、④Spurlingテスト陽性）のうち3項目以上陽性で陽性尤度比が大きく上昇し、臨床推論の確度を高められる。神経症状悪化時は速やかに医師へ連携する。
- post: |
  Spurlingテスト単独では、頚椎神経根症の評価精度に限界があります。

  ・ULTT-A陽性／患側回旋<60°
  ・頚椎牽引で軽減／Spurling陽性
  ・4項目のうち3項目以上そろうと確度が急上昇

  Wainnerクラスターの判定フローは図解にまとめました。

## [kb-hip-fai-movement-mod] 股関節インピンジメント（FAI）に対する動作修正と筋協調アプローチ
- source_id: kb-hip-fai-movement-mod
- origin: knowledge_base
- domain: 運動器・股関節
- topic: 股関節インピンジメント（FAI）の挟み込み回避と日常動作修正
- keywords: 股関節インピンジメント, FAI, FADIR, 鼠径部痛, 動作修正, 深屈曲内旋
- reference: Griffin et al., Br J Sports Med 2016 (Warwick Agreement on femoroacetabular impingement syndrome)
- summary: 股関節インピンジメント症候群（FAI）では、骨形態（Cam/Pincer）そのものは徒手で変えられないが、深屈曲＋内転＋内旋位（FADIR肢位）の反復を避ける動作修正と、股関節外旋筋・深層安定化筋・体幹制御の強化により症状軽減が期待できる。しゃがみ込み時の足部開排や椅子高さ調整、強引な深屈曲ストレッチ回避が実用的。
- post: |
  鼠径部痛（FAI）に「硬いから深屈曲ストレッチ」、実は関節唇の挟み込みを煽っています。

  ・骨形態そのものは徒手で変わらない
  ・FADIR肢位を避ける椅子高さ・しゃがみ方修正
  ・股外旋筋と体幹制御の強化を優先

  NG動作と修正の対比は図解にまとめました。

## [kb-cts-splint-assessment] 手根管症候群（CTS）の初期評価と手関節中間位スプリント
- source_id: kb-cts-splint-assessment
- origin: knowledge_base
- domain: 運動器・手部
- topic: 手根管症候群における誘発テストの限界と夜間中間位固定
- keywords: 手根管症候群, CTS, Phalenテスト, Tinel徴候, 中間位スプリント, 母指球筋萎縮
- reference: Erickson et al., JOSPT CPG 2019 (Hand Pain and Sensory Deficits: Carpal Tunnel Syndrome)
- summary: 手根管症候群（CTS）ではPhalenテストやTinel徴候単独での診断精度には限界があり、正中神経領域（母指〜環指橈側）の夜間しびれ・振戦軽減徴候（flick sign）・2点識別覚・母指球筋萎縮（OKサインや外転筋力低下）を統合して評価する。軽〜中等度の保存療法では手関節中間位を保つ夜間スプリントがJOSPTガイドラインで強く推奨されている。
- post: |
  手根管症候群（CTS）でPhalen・Tinelだけ確認して終わると、重症度を見落とします。

  ・夜間のしびれ＋手を振ると楽になる訴え
  ・母指球筋の萎縮と外転筋力低下
  ・軽〜中等度は手関節中間位の夜間スプリント

  見逃せない評価と対応は図解にまとめました。

## [kb-mtss-bone-stress-diff] シンスプリント（MTSS）と脛骨疲労骨折の鑑別・負荷管理
- source_id: kb-mtss-bone-stress-diff
- origin: knowledge_base
- domain: 運動器・下腿
- topic: シンスプリント（MTSS）と脛骨疲労骨折の圧痛範囲・ホップ痛鑑別
- keywords: シンスプリント, MTSS, 脛骨疲労骨折, 骨ストレス障害, ホップテスト, 負荷管理
- reference: Winters et al., Br J Sports Med 2018 (Diagnosis and management of medial tibial stress syndrome)
- summary: 脛骨内側ストレス症候群（MTSS：シンスプリント）は脛骨後内側縁に5cm以上のびまん性圧痛を呈するのが特徴。一方、圧痛が5cm未満の1点に限局する場合や、安静時痛・夜間痛、片脚ホップテストでの鋭い局所痛がある場合は脛骨疲労骨折（骨ストレス障害）を疑い、運動継続を避けて速やかに整形外科医へ精査を依頼する。
- post: |
  ランナーの脛内側痛、いつものシンスプリントだと思ったら疲労骨折だったケースは少なくありません。

  ・MTSS：5cm以上に広がるびまん性圧痛
  ・疲労骨折のサイン：1点限局の骨圧痛・夜間痛
  ・片脚ホップで鋭痛が出れば即・医師精査へ

  鑑別の3大サインは図解にまとめました。

## [kb-osgood-load-biomechanics] オスグッド・シュラッター病の負荷管理と下肢連動評価
- source_id: kb-osgood-load-biomechanics
- origin: knowledge_base
- domain: 運動器・膝関節
- topic: オスグッド・シュラッター病における疼痛モニタリングと足関節・骨盤連動評価
- keywords: オスグッド, オスグッド・シュラッター病, 脛骨粗面, 成長期スポーツ障害, 足関節背屈, 負荷調整
- reference: Rathleff et al., Orthop J Sports Med 2020 (Activity Modification and Knee Strengthening for Osgood-Schlatter Disease)
- summary: オスグッド・シュラッター病は脛骨粗面への牽引ストレス過多による成長期障害で、大腿四頭筋の硬さだけでなく、足関節背屈制限や骨盤後傾・体幹後傾による着地時の膝前方剪断力増大が関与する。完全休止一辺倒ではなく、疼痛スケール（NRS 0〜2程度以内）を基準にした段階的活動調整と股・足関節を含めた下肢連動の修正が有効と報告されている。
- post: |
  オスグッド病で「四頭筋ストレッチ＋完全休止」だけでは、復帰後にすぐ痛みがぶり返します。

  ・足関節背屈制限や骨盤後傾が膝牽引を増大
  ・NRS 0〜2以内を基準に活動量を段階調整
  ・足首〜股関節を含めた着地連動を修正

  負荷管理と運動連鎖は図解にまとめました。
