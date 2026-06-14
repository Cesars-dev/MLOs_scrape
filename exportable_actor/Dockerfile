FROM apify/actor-node-playwright:22

COPY package.json ./
RUN npm install --production

COPY . ./

CMD ["node", "main.js"]