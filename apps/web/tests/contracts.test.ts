import { describe,expect,it } from "vitest";
import { makeParser,type Frame } from "../lib/sse";
import { supported } from "../lib/api-routes";
import { externalUrl } from "../lib/api";

describe("SSE frames",()=>{
  it("handles split frames, event IDs, CRLF and comments",()=>{
    const items:Frame[]=[];const parse=makeParser(item=>items.push(item));
    parse(": keepalive\r\n\r\nid: 2\r\nevent: tool_fin");
    parse("ished\r\ndata: {\"step\":1}\r\n\r");
    parse("\nid: 100\nevent: run_finished\ndata: {\"status\":\n");
    parse("data: \"completed\"}\n\n");
    expect(items).toEqual([{id:2,event:"tool_finished",data:{step:1}},{id:100,event:"run_finished",data:{status:"completed"}}]);
  });
  it("ignores malformed event data",()=>{
    const items:Frame[]=[];const parse=makeParser(item=>items.push(item));
    parse("data: not-json\n\n");expect(items).toEqual([]);
  });
});
describe("browser proxy boundary",()=>{
  it("accepts only supported path and method pairs",()=>{
    const id="90e11111-1111-1111-1111-111111111111";
    expect(supported("GET",`agent/runs/${id}/events`)).toBe(true);
    expect(supported("GET","auth/me")).toBe(true);
    expect(supported("DELETE","auth/session")).toBe(false);
    expect(supported("POST",`approval-requests/${id}/approve`)).toBe(true);
    expect(supported("DELETE","profile")).toBe(false);
    expect(supported("GET","https://example.com")).toBe(false);
    expect(supported("POST","agent/runs/../../auth/session")).toBe(false);
    expect(supported("GET",`documents/${id}/facts`)).toBe(false);
  });
  it("rejects credential and script URLs",()=>{
    expect(externalUrl("https://example.org/roles")).toBe("https://example.org/roles");
    expect(externalUrl("javascript:alert(1)")).toBe(null);
    expect(externalUrl("https://user:password@example.org/")).toBe(null);
  });
});
