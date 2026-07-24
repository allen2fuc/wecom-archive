
docker-build:
	docker build --platform linux/amd64 -t registry.cn-hangzhou.aliyuncs.com/allen2fuc/wecom-archive:latest .
docker-push:
	docker push registry.cn-hangzhou.aliyuncs.com/allen2fuc/wecom-archive:latest