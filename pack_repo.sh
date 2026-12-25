git grep -Il "" -- . ':!bin/*' ':!build/*' | xargs -I {} sh -c 'echo "=== {} ===" && cat "{}" && echo ""' > repo.txt
split -C 2M -d --additional-suffix=.txt repo.txt czesc_

