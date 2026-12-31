#!/bin/sh
# colima의 가상 머신 안에서 관리자 권한으로 실행한다. jw.sh start가 부른다.
# 컨테이너가 인터넷에는 나가되, 이 맥의 내부 프로그램과 같은 네트워크의 다른 기기에는 접속하지 못하게 막는다.
# 가상 머신이 켜질 때마다 Docker보다 먼저 적용된다.
set -eu
cat > /usr/local/sbin/jw-fence <<'RULES'
#!/bin/sh
set -eu
iptables -w -N DOCKER-USER 2>/dev/null || true # Docker가 만드는 사슬. 이미 있으면 규칙을 그대로 둔다.
iptables -w -N JW-FENCE 2>/dev/null || true
iptables -w -F JW-FENCE
# 이미지를 만드는 컨테이너는 Docker의 기본 네트워크(docker0)를 쓴다. 인터넷에서 돌아오는 답도 사설 주소로 향하므로, 이미 맺은 연결의 답만 통과시킨다.
iptables -w -A JW-FENCE -o docker0 -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
# 이름을 찾는 DNS만 가상 머신이 쓰는 서버로 보낸다.
for server in $(cat /run/systemd/resolve/resolv.conf /etc/resolv.conf 2>/dev/null | awk '$1 == "nameserver" && $2 !~ /:|^127\./ { print $2 }' | sort -u); do
  for kind in udp tcp; do iptables -w -A JW-FENCE -d "$server" -p "$kind" --dport 53 -j RETURN; done
done
for private in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
  iptables -w -A JW-FENCE -d "$private" -j REJECT --reject-with icmp-admin-prohibited
done
# 컨테이너끼리의 접속(br-)은 막지 않는다.
iptables -w -C DOCKER-USER ! -o br-+ -j JW-FENCE 2>/dev/null || iptables -w -I DOCKER-USER ! -o br-+ -j JW-FENCE
# 가상 머신에서 실행되는 프로그램에도 접속하지 못한다.
iptables -w -C INPUT -i br-+ -m conntrack --ctstate NEW -j REJECT --reject-with icmp-admin-prohibited 2>/dev/null || iptables -w -I INPUT -i br-+ -m conntrack --ctstate NEW -j REJECT --reject-with icmp-admin-prohibited
RULES
chmod 755 /usr/local/sbin/jw-fence
if [ -d /run/systemd/system ]; then
  cat > /etc/systemd/system/jw-fence.service <<'UNIT'
[Unit]
After=systemd-resolved.service network-online.target
Wants=network-online.target
Before=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/jw-fence

[Install]
WantedBy=multi-user.target
RequiredBy=docker.service
UNIT
  systemctl daemon-reload
  systemctl --quiet enable jw-fence.service
fi
/usr/local/sbin/jw-fence
