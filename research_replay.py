"""Independently recompute archived research data and optionally redraw the figure."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

import research
import research_artifacts


def verify(archive, supplements, questions, output=None):
    for q, record in supplements.items():
        paths=record["files"]
        payload=json.loads(archive.read("research/"+paths["report"]))
        report=payload["report"]
        if report["question"]!=q or report["source"]!=record["source"] or report["sha256"]!=record["sourceHash"]:
            raise ValueError("科研报告与来源不一致")
        if payload["review"]!=record["review"] or payload["caption"]!=record["caption"]:
            raise ValueError("科研复核意见与报告不一致")
        raw=questions[q][1][record["source"]]
        try:
            research.verify_publication(raw,q,report,payload.get("review"))
        except research.HTTPException as exc:
            raise ValueError(str(exc.detail)) from exc
        if research_artifacts.csv_text(report).encode("utf8")!=archive.read("research/"+paths["data"]):
            raise ValueError("科研绘图 CSV 与复算不一致")
        if output:
            folder=output/q
            folder.mkdir(parents=True,exist_ok=False)
            version=payload.get("plotVersion")
            if version not in ((3,research_artifacts.PLOT_VERSION) if "chart" in report else (2,)):
                raise ValueError("绘图版本不一致")
            research_artifacts.draw(report,folder,version)
            for name,label in [("figure.png","figure"),("figure.pdf","vector")]:
                digest=hashlib.sha256((folder/name).read_bytes()).hexdigest()
                print(q,name,"字节一致" if digest==record["hashes"][label] else "字节不同，请比对图面")
        print(q+" 科研报告与绘图数据复算一致")


def main():
    from series_replay import load_delivery
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--output",type=Path,help="可选，使用已安装 matplotlib 的 Python 重新绘图")
    args=parser.parse_args()
    questions,_=load_delivery(args.archive)
    with zipfile.ZipFile(args.archive) as archive:
        manifest=json.loads(archive.read("review/dependencies.json"))
        verify(archive,manifest.get("research",{}),questions,args.output)


if __name__=="__main__":
    main()
