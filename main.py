"""CLI do us-deals-engine."""
import argparse
import sys

import database as db


def main():
    p = argparse.ArgumentParser(description="US Amazon deals pipeline")
    p.add_argument("--fetch", action="store_true", help="lê RSS e grava novos deals")
    p.add_argument("--enrich", action="store_true", help="gera copy em inglês via Gemini")
    p.add_argument("--build", action="store_true", help="gera site/")
    p.add_argument("--publish", action="store_true", help="exporta queue/shorts_queue.json")
    p.add_argument("--deploy", action="store_true", help="publica site/")
    p.add_argument("--all", action="store_true", help="fetch + enrich + build + publish")
    a = p.parse_args()
    if not any(vars(a).values()):
        p.print_help()
        return 1

    db.init_db()
    if a.all or a.fetch:
        import ingestor
        ingestor.fetch()
    if a.all or a.enrich:
        import ai_writer
        ai_writer.enrich()
    if a.all or a.build:
        import site_builder
        site_builder.build()
    if a.all or a.publish:
        import publisher
        publisher.publish()
    if a.deploy:
        import deploy
        deploy.deploy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
