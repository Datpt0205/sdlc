# Tạo demo repo bên trong container api (sau khi `docker compose up`)
# rồi in đường dẫn container để dán vào form New Run.

docker compose exec api sh -lc @'
set -e
rm -rf /workspace/demo-repo
cp -r /fixtures/demo-python-app /workspace/demo-repo
cd /workspace/demo-repo
git init -b main -q
git -c user.name="Fixture Bot" -c user.email="fixture@local" add -A
git -c user.name="Fixture Bot" -c user.email="fixture@local" commit -q -m "initial demo app"
echo "Demo repo san sang."
'@

Write-Host ""
Write-Host "Dán vào form New Run (http://localhost:3000/runs/new):"
Write-Host "  Repository path : /workspace/demo-repo"
Write-Host "  Base branch     : main"
Write-Host "  Spec path       : /fixtures/specs/add-health-endpoint.md"
